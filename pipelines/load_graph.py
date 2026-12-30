"""Copy accounts and transfers from PostgreSQL to Neo4j, then check that both agree.

Run:  uv run python pipelines/load_graph.py

PostgreSQL is the source of truth. The graph is only a copy, so it is safe to rebuild.
"""

import os

import neo4j
import psycopg
from aml_agent.money_flow import connect_neo4j
from dotenv import load_dotenv
from psycopg.rows import dict_row

BATCH = 5000


def load(driver: neo4j.Driver, conn: psycopg.Connection) -> None:
    run = driver.execute_query
    print("Clearing the old copy")
    with driver.session() as session:
        session.run("MATCH (a:Account) CALL (a) { DETACH DELETE a } IN TRANSACTIONS").consume()
    run("CREATE CONSTRAINT account_id IF NOT EXISTS FOR (a:Account) REQUIRE a.id IS UNIQUE")
    # Reading in batches (a named cursor) only works inside a transaction.
    with conn.transaction():
        with conn.cursor(name="accounts", row_factory=dict_row) as cursor:
            cursor.execute("SELECT account_id AS id FROM bank.accounts")
            while rows := cursor.fetchmany(BATCH):
                run("UNWIND $rows AS r CREATE (:Account {id: r.id})", rows=rows)
        with conn.cursor(name="transactions", row_factory=dict_row) as cursor:
            cursor.execute(
                """SELECT txn_id, ts, from_account, to_account, amount_usd::float AS amount_usd
                FROM bank.transactions WHERE from_account <> to_account"""
            )
            done = 0
            while rows := cursor.fetchmany(BATCH):
                run(
                    """UNWIND $rows AS r
                    MATCH (a:Account {id: r.from_account}) MATCH (b:Account {id: r.to_account})
                    CREATE (a)-[t:SENT]->(b)
                    SET t = {txn_id: r.txn_id, ts: r.ts, amount_usd: r.amount_usd}""",
                    rows=rows,
                )
                done += len(rows)
                print(f"  {done:,} transfers", end="\r")

    graph = run("MATCH ()-[t:SENT]->() RETURN count(t), sum(t.amount_usd)").records[0]
    table = conn.execute(
        "SELECT count(*), sum(amount_usd) FROM bank.transactions WHERE from_account <> to_account"
    ).fetchone()
    print(f"\nPostgreSQL: {table[0]:,} transfers. Neo4j: {graph[0]:,} transfers.")
    if graph[0] != table[0] or abs(graph[1] / float(table[1]) - 1) > 1e-9:
        raise SystemExit("The two databases do not match. Run this again.")
    print("Counts and totals match.")


def main() -> None:
    load_dotenv(".env")
    if not os.getenv("NEO4J_URI"):
        raise SystemExit("Put NEO4J_URI, NEO4J_USERNAME and NEO4J_PASSWORD in .env first.")
    user = os.getenv("NEO4J_USERNAME") or "neo4j"
    with (
        connect_neo4j(os.environ["NEO4J_URI"], user, os.environ["NEO4J_PASSWORD"]) as driver,
        psycopg.connect(os.environ["DATABASE_AGENT_URL"]) as conn,
    ):
        try:
            driver.verify_connectivity()
        except neo4j.exceptions.AuthError:
            raise SystemExit(
                "Neo4j refused the login. Copy NEO4J_USERNAME and NEO4J_PASSWORD from the file you"
                " downloaded. On Aura the username is often the instance ID, not neo4j."
            ) from None
        load(driver, conn)


if __name__ == "__main__":
    main()
