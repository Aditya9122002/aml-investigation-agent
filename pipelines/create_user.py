"""Create a login, or change its password.

Run:  uv run python pipelines/create_user.py
"""

import getpass
import os

import psycopg
from aml_agent.auth import hash_password
from dotenv import load_dotenv


def save_user(admin_url: str, username: str, password: str, role: str) -> None:
    with psycopg.connect(admin_url) as conn:
        conn.execute(
            """INSERT INTO app.users (username, password_hash, role) VALUES (%s, %s, %s)
            ON CONFLICT (username) DO UPDATE
            SET password_hash = excluded.password_hash, role = excluded.role""",
            (username, hash_password(password), role),
        )


def main() -> None:
    load_dotenv(".env")
    username = input("Username: ").strip()
    role = input("Role (investigator or viewer) [investigator]: ").strip() or "investigator"
    password = getpass.getpass("Password (12 or more characters, hidden while you type): ")
    if not username or role not in ("investigator", "viewer") or len(password) < 12:
        raise SystemExit("Check the username, the role, and that the password is long enough.")
    if password != getpass.getpass("Type it again: "):
        raise SystemExit("The passwords are different.")
    save_user(os.environ["DATABASE_ADMIN_URL"], username, password, role)
    print(f"Saved {username} as {role}.")


if __name__ == "__main__":
    main()
