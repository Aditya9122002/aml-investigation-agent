"""Optional Langfuse tracing. Without keys it does nothing.

Only masked text gets here, because the agent masks everything before calling the LLM.
"""

import logging
import os
from contextlib import contextmanager
from functools import lru_cache

logger = logging.getLogger(__name__)


@lru_cache
def _client():
    if not (os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")):
        return None
    try:
        from langfuse import Langfuse

        return Langfuse()
    except Exception:
        logger.exception("Langfuse could not start")
        return None


@contextmanager
def observe_run(name: str, metadata: dict):
    client = _client()
    if not client:
        yield
        return
    try:
        with client.start_as_current_observation(name=name, as_type="agent", metadata=metadata):
            yield
    finally:
        client.flush()


@contextmanager
def observe_generation(model: str, messages: list[dict]):
    client = _client()
    if not client:
        yield lambda result: None
        return
    with client.start_as_current_observation(
        name="groq", as_type="generation", model=model, input=messages
    ) as span:

        def record(result) -> None:
            message = result.choices[0].message
            calls = [
                {"name": c.function.name, "arguments": c.function.arguments}
                for c in message.tool_calls or []
            ]
            usage = result.usage
            span.update(
                output={"text": message.content, "tool_calls": calls},
                usage_details={"input": usage.prompt_tokens, "output": usage.completion_tokens}
                if usage
                else None,
            )

        yield record
