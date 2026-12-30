"""Both graph backends must give the right answer, and the same answer."""

import os
import ssl
from datetime import date

import neo4j
import pytest
from aml_agent.money_flow import FlowWithFallback, Neo4jFlow, PostgresFlow, connect_neo4j
from conftest import HUB, MULE, B, C, acc

QUESTIONS = ["fan_in", "fan_out", "cycle", "pass_through", "top_counterparties"]


@pytest.fixture
def flow(agent_conn):
    return PostgresFlow(agent_conn)


def test_cycle_finds_the_money_coming_home(flow):
    answer = flow.ask("cycle", HUB)
    assert answer["found"] and answer["hops"] == 3
    assert answer["path"] == [HUB, B, C, HUB]
    assert answer["transactions"] == ["TXN-0000007", "TXN-0000008", "TXN-0000009"]


def test_no_cycle_for_a_mule(flow):
    assert flow.ask("cycle", MULE)["found"] is False


def test_fan_out_counts_other_accounts_only(flow):
    answer = flow.ask("fan_out", HUB)
    assert answer["day"] == "2022-09-02"
    assert answer["different_counterparties"] == 6
    assert answer["total_usd"] == 6021


def test_pass_through(flow):
    answer = flow.ask("pass_through", MULE)
    assert answer["found"] and answer["sent_as_percent_of_received"] == 99


def test_one_day_only_when_a_day_is_given(flow):
    quiet = flow.ask("fan_out", HUB, date(2022, 9, 3))
    assert (quiet["day"], quiet["different_counterparties"]) == ("2022-09-03", 1)
    assert quiet["found"] is False
    assert flow.ask("pass_through", MULE, date(2022, 9, 6))["found"] is False


def test_unknown_account_is_not_an_error(flow):
    for question in QUESTIONS:
        assert flow.ask(question, "999-800000000")["found"] is False


def test_falls_back_to_postgres_when_neo4j_is_down(flow):
    driver = neo4j.GraphDatabase.driver(
        "bolt://127.0.0.1:1", auth=("neo4j", "x"), connection_timeout=1,
        max_transaction_retry_time=1,
    )  # fmt: skip
    with driver:
        both = FlowWithFallback(Neo4jFlow(driver), flow)
        assert both.ask("cycle", HUB)["found"]
        assert both.name == "postgres"


def test_encrypted_neo4j_address_is_always_checked(monkeypatch):
    seen = {}
    monkeypatch.setattr(
        neo4j.GraphDatabase, "driver", lambda uri, **options: seen.update(options, uri=uri)
    )
    connect_neo4j("neo4j+s://abc.databases.neo4j.io", "neo4j", "x")
    context = seen["ssl_context"]
    assert seen["uri"] == "neo4j://abc.databases.neo4j.io"
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    seen.clear()
    connect_neo4j("bolt://127.0.0.1:7687", "neo4j", "x")
    assert "ssl_context" not in seen


@pytest.mark.skipif(not os.getenv("NEO4J_TEST_URI"), reason="needs a Neo4j test server")
def test_neo4j_gives_the_same_answers_as_postgres(flow, agent_conn):
    from pipelines.load_graph import load

    auth = ("neo4j", os.environ["NEO4J_TEST_PASSWORD"])
    with neo4j.GraphDatabase.driver(os.environ["NEO4J_TEST_URI"], auth=auth) as driver:
        load(driver, agent_conn)
        graph = Neo4jFlow(driver)
        for account in [acc(n) for n in range(1, 10)]:
            for question in QUESTIONS:
                for day in (None, date(2022, 9, 2), date(2022, 9, 5)):
                    expected = flow.ask(question, account, day)
                    assert graph.ask(question, account, day) == expected, (question, day)
        with driver.session(default_access_mode=neo4j.READ_ACCESS) as session:
            with pytest.raises(neo4j.exceptions.ClientError):
                session.run("CREATE (:Account {id: 'x'})").consume()
