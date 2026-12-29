"""The weaker logins must point at the same database as the admin login."""

import pytest

from pipelines.setup_database import role_url


@pytest.mark.parametrize(
    "admin, expected",
    [
        (  # Supabase
            "postgresql://postgres.abc:old@pooler.example.com:5432/postgres?sslmode=require",
            "postgresql://aml_app.abc:new@pooler.example.com:5432/postgres?sslmode=require",
        ),
        (  # local, Windows
            "postgresql://postgres:@127.0.0.1:5433/postgres",
            "postgresql://aml_app:new@127.0.0.1:5433/postgres",
        ),
        (  # local, Linux: a socket file instead of a host name
            "postgresql://postgres:@/postgres?host=/tmp/pg",
            "postgresql://aml_app:new@/postgres?host=/tmp/pg",
        ),
    ],
)
def test_role_url_changes_only_the_login(admin, expected):
    assert role_url(admin, "aml_app", "new") == expected
