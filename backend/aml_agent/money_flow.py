"""Money-flow questions, answered by Neo4j or by PostgreSQL.

Both backends answer the same five fixed questions and return the same shape. Neo4j is the
main one. PostgreSQL is the fallback, because a free Neo4j database pauses when unused.
The LLM picks a question by name. It can never send its own SQL or Cypher.

fan_in, fan_out and pass_through describe one day. Without a day they pick the busiest one.
"""

import logging
import ssl
from datetime import date
from typing import Literal, Protocol

import certifi
import neo4j
from neo4j.exceptions import DriverError, Neo4jError
from psycopg import Connection
from psycopg.rows import dict_row

from .alert_rules import FAN_LIMIT

Question = Literal["fan_in", "fan_out", "cycle", "pass_through", "top_counterparties"]
logger = logging.getLogger(__name__)

MAX_ROWS = 8
CYCLE_MAX_HOPS = 5
# In a cycle, each payment must be close in size to the one before it.
CYCLE_LOW, CYCLE_HIGH = 0.7, 1.3


class MoneyFlow(Protocol):
    name: str

    def ask(self, question: Question, account_id: str, day: date | None = None) -> dict: ...


def connect_neo4j(uri: str, user: str, password: str, **options) -> neo4j.Driver:
    """Connect to Neo4j. An encrypted address (neo4j+s) is always fully checked.

    Aura's certificate comes from an authority that some computers do not know yet. So we also
    trust Mozilla's list, which the certifi package keeps up to date.
    """
    scheme, _, rest = uri.partition("://")
    if scheme.endswith("+s"):
        context = ssl.create_default_context()  # checks the certificate and the host name
        context.load_verify_locations(certifi.where())
        # The driver takes our list only with the plain scheme. The context keeps it encrypted.
        uri, options["ssl_context"] = f"{scheme.removesuffix('+s')}://{rest}", context
    return neo4j.GraphDatabase.driver(uri, auth=(user, password), **options)


def _shape_fan(rows: list[dict], total: dict | None) -> dict:
    if not total:
        return {"found": False}
    return {
        "found": total["counterparties"] >= FAN_LIMIT,
        "day": str(total["day"]),
        "different_counterparties": total["counterparties"],
        "transfer_count": total["transfers"],
        "total_usd": float(total["total_usd"]),
        "transactions_shown": len(rows),
        "transactions": rows,
    }


def _shape_pass_through(row: dict | None) -> dict:
    if not row:
        return {"found": False}
    received, sent = float(row["received_usd"]), float(row["sent_usd"])
    return {
        "found": 0.8 <= sent / received <= 1.2,
        "day": str(row["day"]),
        "received_usd": received,
        "sent_usd": sent,
        "sent_as_percent_of_received": round(100 * sent / received),
    }


class PostgresFlow:
    name = "postgres"

    def __init__(self, conn: Connection):
        self.conn = conn

    def _rows(self, query: str, params: dict) -> list[dict]:
        with self.conn.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(query, params).fetchall()

    def ask(self, question: Question, account_id: str, day: date | None = None) -> dict:
        return getattr(self, f"_{question}")({"id": account_id, "rows": MAX_ROWS, "day": day})

    def _fan_in(self, params: dict) -> dict:
        total = self._rows(
            """SELECT ts::date AS day, count(DISTINCT from_account) AS counterparties,
                count(*) AS transfers, sum(amount_usd) AS total_usd
            FROM bank.transactions WHERE to_account = %(id)s AND from_account <> to_account
                AND (%(day)s::date IS NULL OR ts::date = %(day)s::date)
            GROUP BY 1 ORDER BY 2 DESC, 4 DESC, 1 LIMIT 1""",
            params,
        )
        if not total:
            return {"found": False}
        rows = self._rows(
            """SELECT txn_id FROM bank.transactions
            WHERE to_account = %(id)s AND from_account <> to_account AND ts::date = %(day)s
            ORDER BY amount_usd DESC, txn_id LIMIT %(rows)s""",
            params | {"day": total[0]["day"]},
        )
        return _shape_fan([r["txn_id"] for r in rows], total[0])

    def _fan_out(self, params: dict) -> dict:
        total = self._rows(
            """SELECT ts::date AS day, count(DISTINCT to_account) AS counterparties,
                count(*) AS transfers, sum(amount_usd) AS total_usd
            FROM bank.transactions WHERE from_account = %(id)s AND from_account <> to_account
                AND (%(day)s::date IS NULL OR ts::date = %(day)s::date)
            GROUP BY 1 ORDER BY 2 DESC, 4 DESC, 1 LIMIT 1""",
            params,
        )
        if not total:
            return {"found": False}
        rows = self._rows(
            """SELECT txn_id FROM bank.transactions
            WHERE from_account = %(id)s AND from_account <> to_account AND ts::date = %(day)s
            ORDER BY amount_usd DESC, txn_id LIMIT %(rows)s""",
            params | {"day": total[0]["day"]},
        )
        return _shape_fan([r["txn_id"] for r in rows], total[0])

    def _pass_through(self, params: dict) -> dict:
        rows = self._rows(
            """WITH daily AS (
                SELECT ts::date AS day,
                    sum(amount_usd) FILTER (WHERE to_account = %(id)s) AS received_usd,
                    sum(amount_usd) FILTER (WHERE from_account = %(id)s) AS sent_usd
                FROM bank.transactions
                WHERE (to_account = %(id)s OR from_account = %(id)s)
                    AND from_account <> to_account
                    AND (%(day)s::date IS NULL OR ts::date = %(day)s::date)
                GROUP BY 1
            )
            SELECT * FROM daily WHERE received_usd > 0 AND sent_usd > 0
            ORDER BY least(received_usd, sent_usd) DESC, day LIMIT 1""",
            params,
        )
        return _shape_pass_through(rows[0] if rows else None)

    def _top_counterparties(self, params: dict) -> dict:
        rows = self._rows(
            """SELECT CASE WHEN from_account = %(id)s THEN to_account ELSE from_account END
                    AS account_id,
                count(*) FILTER (WHERE from_account = %(id)s) AS sent_count,
                count(*) FILTER (WHERE to_account = %(id)s) AS received_count,
                sum(amount_usd)::float AS total_usd
            FROM bank.transactions
            WHERE (from_account = %(id)s OR to_account = %(id)s) AND from_account <> to_account
            GROUP BY 1 ORDER BY 4 DESC, 1 LIMIT %(rows)s""",
            params,
        )
        return {"found": bool(rows), "counterparties": rows}

    def _cycle(self, params: dict) -> dict:
        rows = self._rows(
            """WITH RECURSIVE path AS (
                SELECT to_account AS here, ts, amount_usd, ARRAY[txn_id] AS txns,
                    ARRAY[from_account, to_account] AS accounts
                FROM bank.transactions
                WHERE from_account = %(id)s AND to_account <> from_account AND amount_usd > 0
                UNION ALL
                SELECT t.to_account, t.ts, t.amount_usd, p.txns || t.txn_id,
                    p.accounts || t.to_account
                FROM path p JOIN bank.transactions t ON t.from_account = p.here
                WHERE p.here <> %(id)s AND cardinality(p.txns) < %(hops)s AND t.ts > p.ts
                    AND t.amount_usd BETWEEN p.amount_usd * %(low)s AND p.amount_usd * %(high)s
                    AND (t.to_account = %(id)s OR t.to_account <> ALL(p.accounts))
            )
            SELECT txns, accounts FROM path WHERE here = %(id)s
            ORDER BY cardinality(txns) DESC, txns LIMIT 1""",
            params | {"hops": CYCLE_MAX_HOPS, "low": CYCLE_LOW, "high": CYCLE_HIGH},
        )
        return _shape_cycle(rows[0] if rows else None)


def _shape_cycle(row: dict | None) -> dict:
    if not row:
        return {"found": False, "longest_path_checked": CYCLE_MAX_HOPS}
    return {
        "found": True,
        "hops": len(row["txns"]),
        "path": row["accounts"],
        "transactions": row["txns"],
    }


class Neo4jFlow:
    name = "neo4j"

    FAN = """
        MATCH ARROW
        WHERE other.id <> $id AND ($day IS NULL OR date(t.ts) = $day)
        WITH date(t.ts) AS day, count(DISTINCT other) AS counterparties, count(t) AS transfers,
            sum(t.amount_usd) AS total_usd, collect(t) AS that_day
        ORDER BY counterparties DESC, total_usd DESC, day LIMIT 1
        UNWIND that_day AS t
        WITH day, counterparties, transfers, total_usd, t ORDER BY t.amount_usd DESC, t.txn_id
        RETURN day, counterparties, transfers, total_usd,
            collect(t.txn_id)[..$rows] AS txns
    """
    QUERIES = {
        "fan_in": FAN.replace("ARROW", "(:Account {id: $id})<-[t:SENT]-(other:Account)"),
        "fan_out": FAN.replace("ARROW", "(:Account {id: $id})-[t:SENT]->(other:Account)"),
        "pass_through": """
            MATCH (a:Account {id: $id})-[t:SENT]-(other:Account)
            WHERE other.id <> $id AND ($day IS NULL OR date(t.ts) = $day)
            WITH date(t.ts) AS day,
                sum(CASE WHEN endNode(t) = a THEN t.amount_usd ELSE 0 END) AS received_usd,
                sum(CASE WHEN startNode(t) = a THEN t.amount_usd ELSE 0 END) AS sent_usd
            WHERE received_usd > 0 AND sent_usd > 0
            RETURN day, received_usd, sent_usd
            ORDER BY CASE WHEN received_usd < sent_usd THEN received_usd ELSE sent_usd END DESC,
                day LIMIT 1
        """,
        "top_counterparties": """
            MATCH (a:Account {id: $id})-[t:SENT]-(other:Account)
            WHERE other.id <> $id
            RETURN other.id AS account_id,
                sum(CASE WHEN startNode(t) = a THEN 1 ELSE 0 END) AS sent_count,
                sum(CASE WHEN endNode(t) = a THEN 1 ELSE 0 END) AS received_count,
                sum(t.amount_usd) AS total_usd
            ORDER BY total_usd DESC, account_id LIMIT $rows
        """,
    }
    # One step of a possible cycle: from where the money is now, to the next account.
    STEP = """
        UNWIND $paths AS p
        MATCH (:Account {id: p.here})-[t:SENT]->(next:Account)
        WHERE t.ts > p.ts AND t.amount_usd >= p.amount_usd * $low
            AND t.amount_usd <= p.amount_usd * $high
            AND (next.id = $id OR NOT next.id IN p.accounts)
        RETURN next.id AS here, t.ts AS ts, t.amount_usd AS amount_usd,
            p.txns + t.txn_id AS txns, p.accounts + next.id AS accounts
    """
    START = """
        MATCH (a:Account {id: $id})-[t:SENT]->(next:Account)
        WHERE next.id <> $id AND t.amount_usd > 0
        RETURN next.id AS here, t.ts AS ts, t.amount_usd AS amount_usd,
            [t.txn_id] AS txns, [a.id, next.id] AS accounts
    """

    def __init__(self, driver: neo4j.Driver):
        self.driver = driver

    def ask(self, question: Question, account_id: str, day: date | None = None) -> dict:
        params = {"id": account_id, "rows": MAX_ROWS, "day": day}
        # READ access makes Neo4j refuse writes in this session.
        with self.driver.session(default_access_mode=neo4j.READ_ACCESS) as session:
            if question == "cycle":
                return _shape_cycle(session.execute_read(self._cycle, params))
            rows = session.execute_read(
                lambda tx: [dict(r) for r in tx.run(self.QUERIES[question], params)]
            )
        if question == "top_counterparties":
            return {"found": bool(rows), "counterparties": rows}
        row = rows[0] if rows else None
        if question == "pass_through":
            return _shape_pass_through(row)
        return _shape_fan(row["txns"], row) if row else {"found": False}

    def _cycle(self, tx, params: dict) -> dict | None:
        """Walk one hop at a time, dropping paths that break the time or amount rule."""
        limits = params | {"low": CYCLE_LOW, "high": CYCLE_HIGH}
        paths, cycles = [dict(r) for r in tx.run(self.START, params)], []
        for _ in range(CYCLE_MAX_HOPS - 1):
            if not paths:
                break
            paths = [dict(r) for r in tx.run(self.STEP, limits | {"paths": paths})]
            cycles += [p for p in paths if p["here"] == params["id"]]
            paths = [p for p in paths if p["here"] != params["id"]]
        return min(cycles, key=lambda p: (-len(p["txns"]), p["txns"])) if cycles else None


class FlowWithFallback:
    """Try Neo4j. If it is paused or unreachable, ask PostgreSQL and say so in the evidence."""

    def __init__(self, main: MoneyFlow, backup: MoneyFlow):
        self.main, self.backup = main, backup
        self.name = main.name

    def ask(self, question: Question, account_id: str, day: date | None = None) -> dict:
        try:
            return self.main.ask(question, account_id, day)
        except (Neo4jError, DriverError, OSError) as error:
            logger.warning("Neo4j failed (%s), using PostgreSQL", type(error).__name__)
            self.main, self.name = self.backup, self.backup.name
            return self.backup.ask(question, account_id, day)
