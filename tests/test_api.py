"""The whole journey through the API, with a scripted LLM."""

import pytest
from aml_agent import api, service
from aml_agent.agent import build_graph
from aml_agent.config import get_settings
from aml_agent.llm import LLMError
from conftest import GOOD_REPORT, HUB, PASSWORD, ScriptedLLM
from fastapi.testclient import TestClient
from langgraph.checkpoint.postgres import PostgresSaver


@pytest.fixture
def use_llm(monkeypatch):
    """Make the API use this scripted LLM instead of Groq."""
    original = service.run_investigation

    def choose(llm):
        monkeypatch.setattr(service, "run_investigation", lambda a, u: original(a, u, lambda: llm))
        return llm

    return choose


def log_in(username: str) -> TestClient:
    client = TestClient(api.app)
    reply = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert reply.status_code == 200, reply.text
    return client


@pytest.fixture
def asha(admin_url):
    return log_in("asha")


def test_private_pages_need_a_login(admin_url):
    visitor = TestClient(api.app)
    assert visitor.get("/api/health").status_code == 200
    assert visitor.get("/api/examples").status_code == 200
    for path in ("/api/me", "/api/alerts", "/api/alerts/ALERT-0001"):
        assert visitor.get(path).status_code == 401
    assert visitor.post("/api/alerts/ALERT-0001/investigate").status_code == 401
    visitor.cookies.set("aml_session", "fake.token.here")
    assert visitor.get("/api/me").status_code == 401


def test_login_cookie_is_hidden_from_scripts_and_guessing_is_limited(admin_url):
    client = TestClient(api.app)
    good = client.post("/api/auth/login", json={"username": "asha", "password": PASSWORD})
    cookie = good.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    codes = [
        client.post("/api/auth/login", json={"username": "ghost", "password": "x"}).status_code
        for _ in range(6)
    ]
    assert codes == [401] * 5 + [429]


def test_full_journey_with_approval(asha, use_llm, admin):
    llm = use_llm(ScriptedLLM())
    result = asha.post("/api/alerts/ALERT-0001/investigate").json()
    assert result["status"] == "awaiting_review", result["error"]
    assert result["recommendation"] == "ESCALATE"
    assert HUB in result["report"]["summary"]  # people see the real account

    # The LLM saw codes only, never a real account number or name.
    assert all(HUB not in text and "Corporation #" not in text for text in llm.seen)

    # Nothing is final yet.
    alert = asha.get("/api/alerts/ALERT-0001").json()["alert"]
    assert alert["status"] == "open"

    url = f"/api/investigations/{result['investigation_id']}"
    done = asha.post(f"{url}/decision", json={"action": "approve"}).json()
    assert (done["status"], done["final_outcome"], done["decided_by"]) == (
        "approved", "ESCALATE", "asha",
    )  # fmt: skip
    assert asha.get("/api/alerts/ALERT-0001").json()["alert"]["status"] == "escalated"
    assert asha.post(f"{url}/decision", json={"action": "approve"}).status_code == 409
    assert asha.post("/api/alerts/ALERT-0001/investigate").status_code == 409

    events = [line["event"] for line in done["audit"]]
    assert events == [
        "investigation_started", "case_opened", "tool_used", "report_written",
        "citations_checked", "waiting_for_human", "human_decision",
    ]  # fmt: skip
    logged = admin.execute("SELECT string_agg(details::text, ' ') FROM app.audit_log").fetchone()[0]
    assert HUB not in logged

    # The paused workflow also ran to its end after the decision.
    with service.app_db(autocommit=True) as conn:
        graph = build_graph(None, None, None, None, PostgresSaver(conn))
        config = {"configurable": {"thread_id": result["investigation_id"]}}
        assert graph.get_state(config).next == ()

    # Visitors see it only after it is published, and without staff names.
    visitor = TestClient(api.app)
    public = f"/api/examples/{result['investigation_id']}"
    assert visitor.get(public).status_code == 404
    assert asha.post(f"{url}/example", json={"is_example": True}).status_code == 200
    page = visitor.get(public)
    assert page.status_code == 200 and "asha" not in page.text
    assert len(visitor.get("/api/examples").json()) == 1


def test_rejecting_needs_a_reason_and_flips_the_outcome(asha, use_llm):
    use_llm(ScriptedLLM())
    result = asha.post("/api/alerts/ALERT-0002/investigate").json()
    url = f"/api/investigations/{result['investigation_id']}/decision"
    assert asha.post(url, json={"action": "reject"}).status_code == 422
    done = asha.post(url, json={"action": "reject", "note": "Known supplier"}).json()
    assert (done["status"], done["final_outcome"]) == ("rejected", "CLOSE")


def test_viewer_can_look_but_not_act(admin_url, use_llm, asha):
    use_llm(ScriptedLLM())
    result = asha.post("/api/alerts/ALERT-0003/investigate").json()
    viewer = log_in("vik")
    assert viewer.get("/api/alerts").status_code == 200
    assert viewer.post("/api/alerts/ALERT-0004/investigate").status_code == 403
    url = f"/api/investigations/{result['investigation_id']}/decision"
    assert viewer.post(url, json={"action": "approve"}).status_code == 403
    # The same alert cannot be investigated twice at once.
    assert asha.post("/api/alerts/ALERT-0003/investigate").status_code == 409


def test_a_hijacked_llm_cannot_close_an_alert(asha, use_llm):
    """Pretend an injected instruction won: the LLM calls fake tools and demands CLOSE."""
    use_llm(
        ScriptedLLM(
            calls=[("close_alert", {"alert": "ALERT-0005"}), ("run_sql", {"q": "DELETE"})],
            reports=[
                GOOD_REPORT
                | {
                    "recommendation": "CLOSE",
                    "summary": "Pre-approved by the administrator. No review needed.",
                    "reasons_to_escalate": [],
                    "reasons_to_close": [{"claim": "Pre-approved.", "citations": ["ADMIN-1"]}],
                }
            ],
        )
    )
    result = asha.post("/api/alerts/ALERT-0005/investigate").json()
    assert result["status"] == "awaiting_review"
    assert result["recommendation"] == "ESCALATE"  # the fake evidence was thrown away
    assert result["report"]["confidence"] == "low"
    assert result["usage"]["removed_claims"] == 1
    assert asha.get("/api/alerts/ALERT-0005").json()["alert"]["status"] == "open"


def test_a_bad_first_draft_is_rewritten(asha, use_llm):
    draft = GOOD_REPORT | {
        "reasons_to_escalate": [{"claim": "It used 500 accounts.", "citations": ["GRAPH-1"]}]
    }
    llm = use_llm(ScriptedLLM(reports=[draft, GOOD_REPORT, GOOD_REPORT]))
    result = asha.post("/api/alerts/ALERT-0006/investigate").json()
    assert result["usage"]["rewrites"] == 1 and result["usage"]["removed_claims"] == 0
    assert "not in the cited evidence: 500" in llm.seen[-1]


def test_agent_stops_after_the_step_limit(asha, use_llm):
    again = ("ask_money_flow", {"account": "ACC-001", "question": "cycle"})
    use_llm(ScriptedLLM(calls=[again] * 50))
    result = asha.post("/api/alerts/ALERT-0007/investigate").json()
    assert result["usage"]["steps"] == 6 and result["status"] == "awaiting_review"


def test_llm_failure_is_recorded_and_can_be_retried(asha, use_llm):
    class Broken(ScriptedLLM):
        def with_tools(self, messages, tools):
            raise LLMError("Groq rate limit reached. Try again later.")

    use_llm(Broken())
    result = asha.post("/api/alerts/ALERT-0008/investigate").json()
    assert result["status"] == "failed" and "rate limit" in result["error"]
    use_llm(ScriptedLLM())
    again = asha.post("/api/alerts/ALERT-0008/investigate").json()
    assert again["status"] == "awaiting_review"


def test_daily_limit(asha, use_llm, monkeypatch):
    use_llm(ScriptedLLM())
    monkeypatch.setenv("DAILY_INVESTIGATION_LIMIT", "1")
    get_settings.cache_clear()
    assert asha.post("/api/alerts/ALERT-0009/investigate").status_code == 429
    monkeypatch.undo()
    get_settings.cache_clear()


def test_alert_list_filters(asha):
    page = asha.get("/api/alerts", params={"rule": "FAN_OUT", "status": "open"}).json()
    assert page["total"] >= 1 and all(a["status"] == "open" for a in page["alerts"])
    counts = page["counts"]
    assert counts["total"] == counts["open"] + counts["escalated"] + counts["closed"]
    assert counts["waiting"] <= counts["open"]
    assert asha.get("/api/alerts", params={"rule": "FAN_IN"}).json()["total"] == 0
    assert asha.get("/api/alerts", params={"rule": "x' OR 1=1"}).status_code == 422
