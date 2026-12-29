"""Entry point for Vercel and for local runs: uv run uvicorn main:app --app-dir backend"""

from aml_agent.api import app

__all__ = ["app"]
