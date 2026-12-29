"""Create the tables, load the sample and set up the restricted logins.

Run:  uv run python pipelines/setup_database.py            (first time)
      uv run python pipelines/setup_database.py --reset    (delete everything and rebuild)

It needs DATABASE_ADMIN_URL in .env. It creates two weaker logins with random passwords
and saves their connection strings to .env, so nobody has to type them.
"""

import argparse
import os
import secrets
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg
from dotenv import load_dotenv, set_key
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.rows import dict_row

MIGRATIONS = Path("backend/migrations")
DATA = Path("data/processed")
TABLES = [
    ("bank.customers", "customers"),
    ("bank.accounts", "accounts"),
    ("bank.transactions", "transactions"),
    ("bank.alerts", "alerts"),
    ("evaluation.transaction_labels", "transaction_labels"),
    ("evaluation.alert_truth", "alert_truth"),
    ("evaluation.sample_facts", "sample_facts"),
]
ROLES = {"aml_agent": "DATABASE_AGENT_URL", "aml_app": "DATABASE_APP_URL"}


def role_url(admin_url: str, role: str, password: str) -> str:
    """Swap the login in the admin URL. Supabase usernames look like postgres.PROJECT."""
    parts = urlsplit(admin_url)
    _, dot, project = (parts.username or "").partition(".")
    # Can be empty: a local database on Linux uses a socket file, given as ?host=/path.
    host = parts.netloc.rpartition("@")[2]
    login = f"{quote(role + dot + project)}:{quote(password)}"
    return urlunsplit(parts._replace(netloc=f"{login}@{host}"))


def load_tables(conn: psycopg.Connection, data: Path) -> None:
    for table, name in TABLES:
        target = sql.Identifier(*table.split("."))
        if conn.execute(sql.SQL("SELECT EXISTS (SELECT FROM {})").format(target)).fetchone()[0]:
            print(f"  {table}: already loaded, skipped")
            continue
        path = data / f"{name}.csv"
        with path.open("rb") as source:
            columns = source.readline().decode().strip().split(",")
            copy = sql.SQL("COPY {} ({}) FROM STDIN (FORMAT csv)").format(
                target, sql.SQL(", ").join(map(sql.Identifier, columns))
            )
            with conn.cursor() as cursor:
                with cursor.copy(copy) as stream:
                    while chunk := source.read(1 << 20):
                        stream.write(chunk)
                print(f"  {table}: {cursor.rowcount:,} rows")


def setup(admin_url: str, data: Path = DATA, reset: bool = False) -> dict[str, str]:
    urls = {}
    with psycopg.connect(admin_url) as conn:
        if reset:
            conn.execute("DROP SCHEMA IF EXISTS app, evaluation, bank CASCADE")
        conn.execute((MIGRATIONS / "001_schema.sql").read_text())
        load_tables(conn, data)
        conn.execute((MIGRATIONS / "002_roles.sql").read_text())
        for role, variable in ROLES.items():
            password = secrets.token_urlsafe(24)
            conn.execute(
                sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), password)
            )
            urls[variable] = role_url(admin_url, role, password)

    # LangGraph keeps its saved progress (checkpoints) in its own tables.
    with psycopg.connect(admin_url, autocommit=True, row_factory=dict_row) as conn:
        conn.execute("SET search_path TO app, public")
        PostgresSaver(conn).setup()
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            conn.execute(
                sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON app.{} TO aml_app").format(
                    sql.Identifier(table)
                )
            )
        conn.execute("GRANT SELECT ON app.checkpoint_migrations TO aml_app")
        conn.execute("ANALYZE")
    return urls


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", help="delete all tables first")
    args = parser.parse_args()
    load_dotenv(".env")
    admin_url = os.getenv("DATABASE_ADMIN_URL")
    if not admin_url:
        raise SystemExit("Put DATABASE_ADMIN_URL in .env first. See .env.example.")
    if args.reset:
        answer = input("This deletes ALL investigations, users and audit logs. Type RESET: ")
        if answer != "RESET":
            raise SystemExit("Nothing was changed.")
    for variable, url in setup(admin_url, reset=args.reset).items():
        set_key(".env", variable, url)
    print("Done. DATABASE_AGENT_URL and DATABASE_APP_URL were saved to .env.")


if __name__ == "__main__":
    main()
