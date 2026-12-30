"""The only things the agent can do. All are read-only and have typed inputs."""

from datetime import date
from typing import Literal

from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .alert_rules import RULE_DAYS
from .masking import Masker
from .money_flow import MoneyFlow, Question
from .rules_search import TOPICS, search_rules

TXN_COLUMNS = """txn_id, ts, from_account, to_account, amount_paid::float AS amount_paid,
    currency_paid, amount_usd::float AS amount_usd, payment_format"""
# These questions look at one day. The others always cover the whole sample, so they say so.
ONE_DAY = ("fan_in", "fan_out", "pass_through")
PERIOD = "all days, 1-10 September 2022"
Topic = Literal["unusual_transactions", "money_mules", "reporting_suspicion", "customer_risk"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileArgs(Strict):
    """Customer profile and activity totals for an account you have already seen."""

    account: str = Field(description="Account code, such as ACC-002")


class TransactionsArgs(Strict):
    """List single transactions of an account, largest first. Returns at most 10."""

    account: str = Field(description="Account code, such as ACC-001")
    direction: Literal["in", "out", "both"] = "both"
    day: date | None = Field(None, description="Only this day, as YYYY-MM-DD")


class MoneyFlowArgs(Strict):
    """Ask one money-flow question about an account.

    fan_in: received from 5 or more accounts in one day. fan_out: sent to 5 or more in one day.
    pass_through: sent out on the day it came in. These three look at one day. For the alert's
    account that is the day the alert is about, unless you give another day. For other accounts
    it is their busiest day. cycle: money that returns to the account. top_counterparties: who
    it trades with most.
    """

    account: str = Field(description="Account code, such as ACC-001")
    question: Question
    day: date | None = Field(
        None, description="Another day, as YYYY-MM-DD. Not for cycle or top_counterparties"
    )


class RulesArgs(Strict):
    """Read the official RBI KYC/AML rule passages on one topic.

    unusual_transactions: what a bank must monitor and what makes a transaction suspicious.
    money_mules: accounts used to move money for others. reporting_suspicion: reports to the
    Financial Intelligence Unit. customer_risk: how a customer's risk rating affects monitoring.
    """

    topic: Topic


TOOLS: dict[str, type[Strict]] = {
    "get_account_overview": ProfileArgs,
    "list_transactions": TransactionsArgs,
    "ask_money_flow": MoneyFlowArgs,
    "search_rbi_rules": RulesArgs,
}


def tool_schemas() -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": " ".join((args.__doc__ or "").split()),
                "parameters": args.model_json_schema(),
            },
        }
        for name, args in TOOLS.items()
    ]


class ToolBox:
    """Runs tools and files every result as evidence that a report can cite."""

    def __init__(self, conn: Connection, flow: MoneyFlow, masker: Masker, evidence: dict):
        self.conn, self.flow, self.masker, self.evidence = conn, flow, masker, evidence

    def _rows(self, query: str, params: dict) -> list[dict]:
        with self.conn.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(query, params).fetchall()

    def _file(self, evidence_id: str, kind: str, data: dict) -> dict:
        data = self.masker.mask_data(data)
        self.evidence[evidence_id] = {"kind": kind, "data": data}
        return {"evidence_id": evidence_id, **data}

    def _next_id(self, prefix: str) -> str:
        used = sum(key.startswith(f"{prefix}-") for key in self.evidence)
        return f"{prefix}-{used + 1}"

    def run(self, name: str, arguments: dict) -> dict:
        """Run a tool the LLM asked for. Mistakes come back as text, never as a crash."""
        if name not in TOOLS:
            return {"error": f"Unknown tool. Use one of: {', '.join(TOOLS)}"}
        try:
            args = TOOLS[name].model_validate(arguments)
        except ValidationError as error:
            problems = "; ".join(f"{e['loc']}: {e['msg']}" for e in error.errors())
            return {"error": f"Wrong arguments. {problems}"}
        if isinstance(args, RulesArgs):
            return self.search_rbi_rules(args)
        account_id = self.masker.account(args.account)
        if not account_id:
            return {"error": "Unknown account. Only use account codes you have been shown."}
        return getattr(self, name)(account_id, args)

    def alert(self, alert: dict) -> dict:
        days = self._rows(RULE_DAYS, {"id": alert["account_id"]})[0]
        facts = {k: alert[k] for k in ("account_id", "alert_date", "rules", "reason")}
        facts["rule_days"] = {rule: days[rule] or alert["alert_date"] for rule in alert["rules"]}
        return self._file("ALERT-1", "alert", facts)

    def _alert_day(self, account_id: str, question: Question) -> date | None:
        """The day the alert is about. The code picks it, so the LLM cannot pick a wrong one."""
        alert = self.evidence.get("ALERT-1", {}).get("data")
        if not alert or self.masker.account(alert["account_id"]) != account_id:
            return None
        return date.fromisoformat(alert["rule_days"].get(question.upper(), alert["alert_date"]))

    def get_account_overview(self, account_id: str, _args: ProfileArgs | None = None) -> dict:
        profile = self._rows(
            """SELECT a.account_id, a.bank_name, a.has_full_history, c.name, c.entity_type,
                c.industry, c.risk_rating, c.relationship_years,
                c.expected_monthly_turnover_usd::float
                    AS expected_monthly_turnover_usd,
                (SELECT count(*) FROM bank.accounts o WHERE o.customer_id = c.customer_id)
                    AS accounts_of_this_customer
            FROM bank.accounts a JOIN bank.customers c USING (customer_id)
            WHERE a.account_id = %(id)s""",
            {"id": account_id},
        )
        if not profile:
            return {"error": "Account not found"}
        totals = self._rows(
            """SELECT count(*) FILTER (WHERE to_account <> from_account AND to_account = %(id)s)
                    AS received_count,
                coalesce(sum(amount_usd) FILTER
                    (WHERE to_account <> from_account AND to_account = %(id)s), 0)::float
                    AS received_usd,
                count(*) FILTER (WHERE to_account <> from_account AND from_account = %(id)s)
                    AS sent_count,
                coalesce(sum(amount_usd) FILTER
                    (WHERE to_account <> from_account AND from_account = %(id)s), 0)::float
                    AS sent_usd,
                count(*) FILTER (WHERE to_account = from_account) AS to_itself_count,
                coalesce(max(amount_usd), 0)::float AS largest_usd,
                array_agg(DISTINCT currency_paid) AS currencies,
                min(ts)::date AS first_day, max(ts)::date AS last_day
            FROM bank.transactions WHERE from_account = %(id)s OR to_account = %(id)s""",
            {"id": account_id},
        )
        note = "Profile fields are synthetic. Totals cover 1-10 September 2022 only."
        if (accounts := profile[0]["accounts_of_this_customer"]) > 1:
            # The figure covers all accounts together. Shown next to one account, it misleads.
            del profile[0]["expected_monthly_turnover_usd"]
            note += (
                f" The customer has {accounts} accounts, so no expected turnover is known for"
                " this one."
            )
        if not profile[0]["has_full_history"]:
            note += " This account is outside the sample, so its history is incomplete."
        return self._file(
            self._next_id("ACCOUNT"),
            "account",
            {"profile": profile[0], "activity": totals[0], "note": note},
        )

    def _transactions(self, rows: list[dict]) -> list[dict]:
        return [self._file(row["txn_id"], "transaction", row) for row in rows]

    def list_transactions(self, account_id: str, args: TransactionsArgs) -> dict:
        rows = self._rows(
            f"""SELECT {TXN_COLUMNS}, count(*) OVER () AS matching FROM bank.transactions
            WHERE from_account <> to_account
                AND ((%(way)s <> 'out' AND to_account = %(id)s)
                    OR (%(way)s <> 'in' AND from_account = %(id)s))
                AND (%(day)s::date IS NULL OR ts::date = %(day)s::date)
            ORDER BY bank.transactions.amount_usd DESC, txn_id LIMIT 10""",  # noqa: S608
            {"id": account_id, "way": args.direction, "day": args.day},
        )
        matching = rows[0].pop("matching") if rows else 0
        for row in rows[1:]:
            row.pop("matching")
        return {"matching": matching, "shown": len(rows), "transactions": self._transactions(rows)}

    def ask_money_flow(self, account_id: str, args: MoneyFlowArgs) -> dict:
        day = args.day or self._alert_day(account_id, args.question)
        answer = self.flow.ask(args.question, account_id, day)
        if day and args.question in ONE_DAY:
            answer = {"day": str(day)} | answer  # with no payments at all, still say which day
        result = self._file(
            self._next_id("GRAPH"),
            "graph",
            {"question": args.question, "account": account_id, "source": self.flow.name}
            | ({} if "day" in answer or args.question in ONE_DAY else {"period": PERIOD})
            | answer,
        )
        rows = self._rows(
            f"SELECT {TXN_COLUMNS} FROM bank.transactions"  # noqa: S608
            " WHERE txn_id = ANY(%(ids)s) ORDER BY ts, txn_id",
            {"ids": answer.get("transactions", [])},
        )
        return result | {"transactions": self._transactions(rows)} if rows else result

    def search_rbi_rules(self, args: RulesArgs) -> dict:
        rows = search_rules(self.conn, TOPICS[args.topic])
        if not rows:
            return {"passages": [], "note": "No matching rule passage was found. Do not guess."}
        return {
            "passages": [
                self._file(
                    row["chunk_id"],
                    "rule",
                    {k: row[k] for k in ("document", "page", "content")},
                )
                for row in rows
            ]
        }
