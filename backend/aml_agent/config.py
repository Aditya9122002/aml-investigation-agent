"""Settings, read once from environment variables (or .env on your laptop)."""

import os
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import find_dotenv, load_dotenv


def _env(name: str, default: str = ""):
    return field(default_factory=lambda: os.getenv(name) or default)


@dataclass(frozen=True)
class Settings:
    agent_url: str = _env("DATABASE_AGENT_URL")
    app_url: str = _env("DATABASE_APP_URL")
    groq_api_key: str = _env("GROQ_API_KEY")
    groq_model: str = _env("GROQ_MODEL", "openai/gpt-oss-120b")
    neo4j_uri: str = _env("NEO4J_URI")
    neo4j_user: str = _env("NEO4J_USERNAME", "neo4j")
    neo4j_password: str = _env("NEO4J_PASSWORD")
    jwt_secret: str = _env("JWT_SECRET")
    # Browsers send secure cookies over HTTPS only. Turn this off for local http.
    cookie_secure: bool = field(
        default_factory=lambda: os.getenv("COOKIE_SECURE", "true").lower() != "false"
    )
    daily_investigation_limit: int = field(
        default_factory=lambda: int(os.getenv("DAILY_INVESTIGATION_LIMIT") or 10)
    )


@lru_cache
def get_settings() -> Settings:
    load_dotenv(find_dotenv(usecwd=True))
    return Settings()
