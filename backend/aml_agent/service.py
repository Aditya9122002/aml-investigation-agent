"""Run investigations and record human decisions. All safety rules are enforced here."""

import logging
from collections.abc import Callable
from typing import Literal

import neo4j
import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from psycopg import errors
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .agent import build_graph
from .config import get_settings
from .llm import LLM, GroqLLM, LLMError
from .masking import Masker
from .money_flow import FlowWithFallback, MoneyFlow, Neo4jFlow, PostgresFlow, connect_neo4j
from .tracing import observe_run

logger = logging.getLogger(__name__)
_driver: neo4j.Driver | None = None


class Refused(Exception):
    """The request is valid but not allowed right now. Carries an HTTP status code."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def app_db(**options) -> psycopg.Connection:
    return psycopg.connect(
        get_settings().app_url, row_factory=dict_row, connect_timeout=10, **options
    )


def agent_db() -> psycopg.Connection:
    """The agent's login. PostgreSQL itself blocks writes and hides the answers."""
    return psycopg.connect(get_settings().agent_url, connect_timeout=10)


def flow_for(conn: psycopg.Connection) -> MoneyFlow:
    global _driver
    settings, backup = get_settings(), PostgresFlow(conn)
    if not settings.neo4j_uri:
        return backup
    if _driver is None:
        _driver = connect_neo4j(
            settings.neo4j_uri,
            settings.neo4j_user,
            settings.neo4j_password,
            connection_timeout=5,
            max_transaction_retry_time=5,
        )
    return FlowWithFallback(Neo4jFlow(_driver), backup)


def write_audit(
    conn: psycopg.Connection,
    actor: str,
    event: str,
    details: dict | None = None,
    investigation_id: str | None = None,
) -> None:
    safe = Masker().mask_data(details or {})
    conn.execute(
        "INSERT INTO app.audit_log (investigation_id, actor, event, details)"
        " VALUES (%s, %s, %s, %s)",
        (investigation_id, actor, event, Jsonb(safe)),
    )


def _claim_alert(conn: psycopg.Connection, alert_id: str, username: str) -> tuple[dict, str]:
    """Check the limits and reserve the alert, so it cannot be investigated twice at once."""
    alert = conn.execute("SELECT * FROM bank.alerts WHERE alert_id = %s", (alert_id,)).fetchone()
    if not alert:
        raise Refused(404, "Alert not found")
    if alert["status"] != "open":
        raise Refused(409, "This alert already has a final decision")
    # A server that was stopped mid-run leaves a row behind. Free it after 10 minutes.
    conn.execute(
        """UPDATE app.investigations SET status = 'failed', error = 'Timed out',
            finished_at = now()
        WHERE status = 'running' AND created_at < now() - interval '10 minutes'"""
    )
    # One at a time, so two requests cannot both use the last place in the daily limit.
    conn.execute("SELECT pg_advisory_xact_lock(4021)")
    used = conn.execute(
        "SELECT count(*) AS n FROM app.investigations WHERE created_at > now() - interval '1 day'"
    ).fetchone()["n"]
    if used >= get_settings().daily_investigation_limit:
        raise Refused(429, "Daily investigation limit reached. Try again tomorrow.")
    try:
        row = conn.execute(
            "INSERT INTO app.investigations (alert_id, started_by) VALUES (%s, %s)"
            " RETURNING investigation_id",
            (alert_id, username),
        ).fetchone()
    except errors.UniqueViolation as error:
        raise Refused(409, "This alert is already being investigated") from error
    return alert, str(row["investigation_id"])


def run_investigation(alert_id: str, username: str, make_llm: Callable[[], LLM] = GroqLLM) -> str:
    try:
        llm = make_llm()
    except LLMError as error:
        raise Refused(503, "The AI service is not configured") from error
    with app_db() as conn:
        alert, investigation_id = _claim_alert(conn, alert_id, username)
        write_audit(conn, username, "investigation_started", {"alert": alert_id}, investigation_id)

    with app_db(autocommit=True) as log, app_db(autocommit=True) as saved:

        def audit(event: str, details: dict) -> None:
            write_audit(log, "agent", event, details, investigation_id)

        try:
            graph = build_graph(llm, agent_db, flow_for, audit, PostgresSaver(saved))
            config = {"configurable": {"thread_id": investigation_id}}
            with observe_run("investigation", {"investigation_id": investigation_id}):
                state = graph.invoke({"alert": alert}, config)
        except Exception as error:
            known = isinstance(error, LLMError)
            if not known:
                logger.exception("Investigation %s failed", investigation_id)
            message = str(error) if known else "Unexpected error. See the server log."
            log.execute(
                "UPDATE app.investigations SET status = 'failed', error = %s,"
                " finished_at = now() WHERE investigation_id = %s AND status = 'running'",
                (message, investigation_id),
            )
            audit("investigation_failed", {"error": message})
            return investigation_id

        masker = Masker(state["codes"])
        usage = {
            **vars(llm.usage),
            "steps": state["steps"],
            "rewrites": state["rewrites"],
            "removed_claims": state["removed_claims"],
        }
        with log.transaction():
            log.execute(
                """UPDATE app.investigations
                SET status = 'awaiting_review', recommendation = %s, report = %s, evidence = %s,
                    usage = %s, finished_at = now()
                WHERE investigation_id = %s AND status = 'running'""",
                (
                    state["report"]["recommendation"],
                    Jsonb(masker.unmask_data(state["report"])),
                    Jsonb(masker.unmask_data(state["evidence"])),
                    Jsonb(usage),
                    investigation_id,
                ),
            )
            audit("waiting_for_human", {"recommendation": state["report"]["recommendation"]})
    return investigation_id


def decide(
    investigation_id: str, username: str, action: Literal["approve", "reject"], note: str
) -> None:
    """Record a person's decision. This is the only code that can close or escalate an alert."""
    opposite = {"CLOSE": "ESCALATE", "ESCALATE": "CLOSE"}
    with app_db() as conn:
        row = conn.execute(
            "SELECT * FROM app.investigations WHERE investigation_id = %s FOR UPDATE",
            (investigation_id,),
        ).fetchone()
        if not row:
            raise Refused(404, "Investigation not found")
        if row["status"] != "awaiting_review":
            raise Refused(409, "This investigation is not waiting for a decision")
        advice = row["recommendation"]
        outcome = advice if action == "approve" else opposite[advice]
        conn.execute(
            """UPDATE app.investigations
            SET status = %s, decided_by = %s, decided_at = now(), final_outcome = %s,
                decision_note = %s
            WHERE investigation_id = %s""",
            (
                "approved" if action == "approve" else "rejected",
                username,
                outcome,
                note,
                investigation_id,
            ),
        )
        conn.execute(
            "UPDATE bank.alerts SET status = %s WHERE alert_id = %s",
            ("closed" if outcome == "CLOSE" else "escalated", row["alert_id"]),
        )
        details = {"action": action, "agent_advice": advice, "final_outcome": outcome}
        write_audit(conn, username, "human_decision", details, investigation_id)

    # Let the paused workflow finish. The decision above is already safe in the database.
    try:
        with app_db(autocommit=True) as saved:
            graph = build_graph(None, agent_db, flow_for, lambda *_: None, PostgresSaver(saved))
            graph.invoke(Command(resume=details), {"configurable": {"thread_id": investigation_id}})
    except Exception:
        logger.exception("Workflow %s could not be resumed", investigation_id)
