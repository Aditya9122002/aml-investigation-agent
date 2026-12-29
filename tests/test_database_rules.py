"""The database itself must block unsafe actions, whatever the code or the LLM does."""

import psycopg
import pytest
from psycopg import errors


@pytest.mark.parametrize("login", ["agent_conn", "app_conn"])
def test_nobody_but_the_evaluator_can_read_the_answers(login, request):
    conn = request.getfixturevalue(login)
    with pytest.raises(errors.InsufficientPrivilege):
        conn.execute("SELECT * FROM evaluation.transaction_labels")


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE bank.alerts SET status = 'closed'",
        "DELETE FROM bank.transactions",
        "INSERT INTO app.audit_log (actor, event) VALUES ('agent', 'fake')",
        "SELECT * FROM app.users",
    ],
)
def test_agent_login_can_only_read_bank_data(agent_conn, statement):
    # Even with the read-only default switched off, the login has no rights to write.
    agent_conn.execute("SET default_transaction_read_only = off")
    with pytest.raises(errors.InsufficientPrivilege):
        agent_conn.execute(statement)


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE app.audit_log SET actor = 'x'",
        "DELETE FROM app.audit_log",
        "TRUNCATE app.audit_log",
    ],
)
def test_audit_log_cannot_be_changed_even_by_the_admin(admin, app_conn, change):
    app_conn.execute("INSERT INTO app.audit_log (actor, event) VALUES ('test', 'kept')")
    with pytest.raises(errors.InsufficientPrivilege):
        app_conn.execute(change)
    with pytest.raises(errors.RaiseException, match="append-only"):
        admin.execute(change)


def test_database_refuses_a_decision_without_a_person(app_conn):
    row = app_conn.execute(
        "INSERT INTO app.investigations (alert_id, started_by) VALUES ('ALERT-0012', 'asha')"
        " RETURNING investigation_id"
    ).fetchone()
    with pytest.raises(psycopg.errors.CheckViolation):
        app_conn.execute(
            "UPDATE app.investigations SET status = 'approved', final_outcome = 'CLOSE'"
            " WHERE investigation_id = %s",
            row,
        )
    app_conn.execute(
        "UPDATE app.investigations SET status = 'failed' WHERE investigation_id = %s", row
    )
