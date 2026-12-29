"""HTTP API. Public: saved examples and test results. Everything else needs a login."""

import json
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator

from . import service
from .auth import COOKIE, HOURS, NOBODY, Investigator, User, check_password, make_token
from .config import get_settings

app = FastAPI(
    title="AML Investigation Agent",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
RESULTS = Path(__file__).parent.parent / "results" / "metrics.json"
PAGE_SIZE = 20


@app.exception_handler(service.Refused)
def refused(_: Request, error: service.Refused) -> JSONResponse:
    return JSONResponse({"detail": error.message}, status_code=error.status)


@app.middleware("http")
async def no_cache(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


class Decision(BaseModel):
    action: Literal["approve", "reject"]
    note: str = Field("", max_length=1000)

    @model_validator(mode="after")
    def rejecting_needs_a_reason(self):
        self.note = self.note.strip()
        if self.action == "reject" and len(self.note) < 5:
            raise ValueError("Write a short reason when you reject the recommendation")
        return self


class Example(BaseModel):
    is_example: bool


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/auth/login")
def login(body: Login, response: Response) -> dict:
    with service.app_db() as conn:
        failures = conn.execute(
            """SELECT count(*) AS n FROM app.audit_log WHERE actor = %s AND event = 'login_failed'
                AND created_at > now() - interval '15 minutes'""",
            (body.username,),
        ).fetchone()["n"]
        if failures >= 5:
            raise HTTPException(429, "Too many failed logins. Wait 15 minutes.")
        user = conn.execute(
            "SELECT * FROM app.users WHERE username = %s", (body.username,)
        ).fetchone()
        valid = check_password(body.password, user["password_hash"] if user else NOBODY)
        ok = bool(user) and valid
        service.write_audit(conn, body.username, "login" if ok else "login_failed")
    if not ok:
        raise HTTPException(401, "Wrong username or password")
    response.set_cookie(
        COOKIE,
        make_token(user["username"]),
        max_age=HOURS * 3600,
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="strict",
        path="/api",
    )
    return {"username": user["username"], "role": user["role"]}


@app.post("/api/auth/logout", status_code=204)
def logout(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/api")


@app.get("/api/me")
def me(user: User) -> dict:
    return user


@app.get("/api/alerts")
def alerts(
    _: User,
    status: Literal["open", "closed", "escalated"] | None = None,
    rule: Literal["FAN_IN", "FAN_OUT", "PASS_THROUGH"] | None = None,
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
) -> dict:
    with service.app_db() as conn:
        rows = conn.execute(
            """SELECT a.*, c.name AS customer_name, c.industry, i.status AS investigation_status,
                i.recommendation, count(*) OVER () AS total
            FROM bank.alerts a
            JOIN bank.accounts USING (account_id)
            JOIN bank.customers c USING (customer_id)
            LEFT JOIN LATERAL (
                SELECT status, recommendation FROM app.investigations
                WHERE alert_id = a.alert_id ORDER BY created_at DESC LIMIT 1
            ) i ON true
            WHERE (%(status)s::text IS NULL OR a.status = %(status)s)
                AND (%(rule)s::text IS NULL OR %(rule)s = ANY(a.rules))
            ORDER BY (i.status IS NOT DISTINCT FROM 'awaiting_review') DESC, a.alert_id
            LIMIT %(size)s OFFSET %(skip)s""",
            {"status": status, "rule": rule, "size": PAGE_SIZE, "skip": (page - 1) * PAGE_SIZE},
        ).fetchall()
        counts = conn.execute(
            """SELECT count(*) AS total, count(*) FILTER (WHERE status = 'open') AS open,
                count(*) FILTER (WHERE status = 'escalated') AS escalated,
                count(*) FILTER (WHERE status = 'closed') AS closed,
                (SELECT count(*) FROM app.investigations WHERE status = 'awaiting_review')
                    AS waiting
            FROM bank.alerts"""
        ).fetchone()
    total = rows[0]["total"] if rows else 0
    for row in rows:
        del row["total"]
    return {
        "alerts": rows,
        "total": total,
        "page": page,
        "page_size": PAGE_SIZE,
        "counts": counts,
    }


def _investigation(conn, column: str, value: str, examples_only: bool = False) -> dict | None:
    assert column in ("alert_id", "investigation_id")
    row = conn.execute(
        f"""SELECT i.*, a.reason, a.rules, a.account_id, a.alert_date, c.name AS customer_name
        FROM app.investigations i JOIN bank.alerts a USING (alert_id)
        JOIN bank.accounts USING (account_id) JOIN bank.customers c USING (customer_id)
        WHERE i.{column} = %s AND (i.is_example OR NOT %s)
        ORDER BY i.created_at DESC LIMIT 1""",  # noqa: S608 - column is checked above
        (value, examples_only),
    ).fetchone()
    if row:
        row["audit"] = conn.execute(
            """SELECT created_at, actor, event, details FROM app.audit_log
            WHERE investigation_id = %s ORDER BY event_id""",
            (row["investigation_id"],),
        ).fetchall()
    return row


@app.get("/api/alerts/{alert_id}")
def alert(alert_id: str, _: User) -> dict:
    with service.app_db() as conn:
        row = conn.execute(
            """SELECT a.*, c.name AS customer_name, c.entity_type, c.industry, c.risk_rating,
                c.relationship_years, c.expected_monthly_turnover_usd::float, bank_name
            FROM bank.alerts a JOIN bank.accounts USING (account_id)
            JOIN bank.customers c USING (customer_id) WHERE alert_id = %s""",
            (alert_id,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Alert not found")
        return {"alert": row, "investigation": _investigation(conn, "alert_id", alert_id)}


@app.post("/api/alerts/{alert_id}/investigate")
def investigate(alert_id: str, user: Investigator) -> dict:
    investigation_id = service.run_investigation(alert_id, user["username"])
    with service.app_db() as conn:
        return _investigation(conn, "investigation_id", investigation_id)


@app.post("/api/investigations/{investigation_id}/decision")
def decision(investigation_id: UUID, body: Decision, user: Investigator) -> dict:
    service.decide(str(investigation_id), user["username"], body.action, body.note)
    with service.app_db() as conn:
        return _investigation(conn, "investigation_id", str(investigation_id))


@app.post("/api/investigations/{investigation_id}/example")
def set_example(investigation_id: UUID, body: Example, user: Investigator) -> dict:
    """Show or hide a decided investigation on the public page."""
    with service.app_db() as conn:
        changed = conn.execute(
            """UPDATE app.investigations SET is_example = %s
            WHERE investigation_id = %s AND status IN ('approved', 'rejected')
            RETURNING investigation_id""",
            (body.is_example, investigation_id),
        ).fetchone()
        if not changed:
            raise HTTPException(409, "Only decided investigations can be shown publicly")
        event = "published_as_example" if body.is_example else "removed_from_examples"
        service.write_audit(conn, user["username"], event, {}, str(investigation_id))
    return {"is_example": body.is_example}


@app.get("/api/examples")
def examples() -> list[dict]:
    with service.app_db() as conn:
        return conn.execute(
            """SELECT investigation_id, alert_id, a.reason, a.rules, recommendation, i.status,
                final_outcome, report->>'summary' AS summary, i.created_at
            FROM app.investigations i JOIN bank.alerts a USING (alert_id)
            WHERE is_example ORDER BY i.created_at DESC LIMIT 12"""
        ).fetchall()


@app.get("/api/examples/{investigation_id}")
def example(investigation_id: UUID) -> dict:
    with service.app_db() as conn:
        row = _investigation(conn, "investigation_id", str(investigation_id), examples_only=True)
    if not row:
        raise HTTPException(404, "Example not found")
    # Visitors do not need to know the login names of staff.
    people = {row["started_by"], row["decided_by"]}
    row["started_by"] = row["decided_by"] = "investigator"
    for line in row["audit"]:
        if line["actor"] in people:
            line["actor"] = "investigator"
    return row


@app.get("/api/metrics")
def metrics() -> dict:
    """Test results. Only numbers written by the scripts in evals/ appear here."""
    return json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
