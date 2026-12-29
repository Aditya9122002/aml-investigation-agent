"""A real PostgreSQL with a tiny invented bank, started just for the tests."""

import csv
import os
import shutil
import tempfile
from pathlib import Path

import pytest

# Settings must exist before the app reads them.
os.environ.update(
    {
        "JWT_SECRET": "test-only-secret-test-only-secret-1234",
        "COOKIE_SECURE": "false",
        "DAILY_INVESTIGATION_LIMIT": "100",
        "FASTEMBED_CACHE_PATH": os.getenv("FASTEMBED_CACHE_PATH", ".cache/fastembed"),
        # Never touch real services from tests, even when .env has keys.
        "NEO4J_URI": "",
        "GROQ_API_KEY": "",
        "LANGFUSE_PUBLIC_KEY": "",
    }
)

import pgserver  # noqa: E402
import psycopg  # noqa: E402
from aml_agent.config import get_settings  # noqa: E402
from aml_agent.llm import Reply, Usage  # noqa: E402

from pipelines.create_user import save_user  # noqa: E402
from pipelines.setup_database import setup  # noqa: E402

PASSWORD = "a-test-password"


def acc(n: int) -> str:
    return f"{n}-8000000A{n}"


HUB, B, C, MULE = acc(1), acc(2), acc(3), acc(4)


def _transactions() -> list[tuple]:
    """HUB fans out to 6 accounts and sits in a cycle. MULE passes money straight through."""
    moves = [(f"2022-09-02 0{i}:00:00", HUB, acc(i + 3), 1000 + i) for i in range(1, 7)]
    moves += [
        ("2022-09-03 01:00:00", HUB, B, 50000),
        ("2022-09-03 05:00:00", B, C, 49000),
        ("2022-09-04 02:00:00", C, HUB, 48500),
        ("2022-09-05 01:00:00", B, MULE, 20000),
        ("2022-09-05 09:00:00", MULE, C, 19800),
        ("2022-09-06 09:00:00", HUB, HUB, 999999),
    ]
    return [
        (f"TXN-{n:07d}", ts, a, b, usd, "US Dollar", usd, "US Dollar", usd, "ACH")
        for n, (ts, a, b, usd) in enumerate(moves, start=1)
    ]


def _write_data(folder: Path) -> None:
    accounts = [acc(n) for n in range(1, 10)]
    transactions = _transactions()
    tables = {
        "customers": (
            "customer_id name entity_type industry risk_rating relationship_years"
            " expected_monthly_turnover_usd",
            [(f"C{n}", f"Corporation #{n}", "Corporation", "Retail", "low", 3, 9000)
             for n in range(1, 10)],
        ),
        "accounts": (
            "account_id bank_name customer_id has_full_history",
            [(a, "Test Bank #1", f"C{n}", True) for n, a in enumerate(accounts, start=1)],
        ),
        "transactions": (
            "txn_id ts from_account to_account amount_paid currency_paid amount_received"
            " currency_received amount_usd payment_format",
            transactions,
        ),
        "alerts": (
            "alert_id account_id alert_date rules reason",
            [(f"ALERT-{n:04d}", HUB, "2022-09-02", "{FAN_OUT}",
              "Account sent money to 6 different accounts in one day") for n in range(1, 13)],
        ),
        "transaction_labels": (
            "txn_id is_laundering pattern",
            [(t[0], n in (6, 7, 8), "CYCLE" if n in (6, 7, 8) else "")
             for n, t in enumerate(transactions)],
        ),
        "alert_truth": (
            "alert_id is_suspicious split",
            [(f"ALERT-{n:04d}", True, "dev") for n in range(1, 13)],
        ),
        "sample_facts": ("fact value", [("complete_patterns", 1)]),
    }  # fmt: skip
    for name, (columns, rows) in tables.items():
        with open(folder / f"{name}.csv", "w", newline="", encoding="utf-8") as handle:
            csv.writer(handle, lineterminator="\n").writerows([columns.split(), *rows])


@pytest.fixture(scope="session")
def admin_url():
    folder = Path(tempfile.mkdtemp(prefix="aml-test-", dir=os.getenv("AML_TEST_DIR")))
    data = folder / "csv"
    data.mkdir()
    _write_data(data)
    server = pgserver.get_server(folder / "pg", cleanup_mode="stop")
    url = server.get_uri()
    os.environ.update(setup(url, data))
    get_settings.cache_clear()
    save_user(url, "asha", PASSWORD, "investigator")
    save_user(url, "vik", PASSWORD, "viewer")
    yield url
    server.cleanup()
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def admin(admin_url):
    with psycopg.connect(admin_url, autocommit=True) as conn:
        yield conn


@pytest.fixture
def agent_conn(admin_url):
    with psycopg.connect(get_settings().agent_url, autocommit=True) as conn:
        yield conn


@pytest.fixture
def app_conn(admin_url):
    with psycopg.connect(get_settings().app_url, autocommit=True) as conn:
        yield conn


GOOD_REPORT = {
    "recommendation": "ESCALATE",
    "confidence": "high",
    "summary": "Money left ACC-001 and came back after 3 transfers.",
    "reasons_to_escalate": [
        {"claim": "The money returned after 3 hops.", "citations": ["GRAPH-1"]},
        {"claim": "ACC-001 sent 50,000 US Dollars on 2022-09-03.", "citations": ["TXN-0000007"]},
    ],
    "reasons_to_close": [],
    "missing_information": ["No RBI rule passage was available."],
}


class ScriptedLLM:
    """Plays back fixed answers and remembers everything it was shown."""

    def __init__(self, calls=None, reports=None):
        self.usage = Usage()
        self.calls = list(
            calls
            if calls is not None
            else [("ask_money_flow", {"account": "ACC-001", "question": "cycle"})]
        )
        self.reports = list(reports or [GOOD_REPORT])
        self.seen: list[str] = []

    def with_tools(self, messages, tools):
        self.seen.append(repr(messages))
        if not self.calls:
            return Reply("DONE")
        name, arguments = self.calls.pop(0)
        return Reply("", [{"id": f"c{len(self.seen)}", "name": name, "arguments": arguments}])

    def structured(self, messages, name, schema):
        self.seen.append(repr(messages))
        return self.reports.pop(0) if len(self.reports) > 1 else self.reports[0]
