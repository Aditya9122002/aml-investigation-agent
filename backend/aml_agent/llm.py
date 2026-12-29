"""Groq client with timeouts, rate-limit waits, token counts and optional tracing."""

import json
import time
from dataclasses import dataclass, field
from typing import Protocol

import groq

from .config import get_settings
from .tracing import observe_generation

# Groq's codes for "the model wrote something we could not read". Asking again usually helps.
BROKEN_OUTPUT = {"tool_use_failed", "json_validate_failed", "output_parse_failed"}


class LLMError(RuntimeError):
    pass


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    waited_seconds: float = 0


@dataclass
class Reply:
    text: str
    tool_calls: list[dict] = field(default_factory=list)  # {"id", "name", "arguments"}


class LLM(Protocol):
    usage: Usage

    def with_tools(self, messages: list[dict], tools: list[dict]) -> Reply: ...
    def structured(self, messages: list[dict], name: str, schema: dict) -> dict: ...


class GroqLLM:
    def __init__(self, time_budget: float = 240):
        settings = get_settings()
        if not settings.groq_api_key:
            raise LLMError("GROQ_API_KEY is not set")
        self.model = settings.groq_model
        self.client = groq.Groq(api_key=settings.groq_api_key, timeout=60, max_retries=0)
        self.deadline = time.monotonic() + time_budget
        self.usage = Usage()

    def _call(self, **options):
        temperature = 0.0
        for attempt in range(6):
            try:
                with observe_generation(self.model, options["messages"]) as trace:
                    result = self.client.chat.completions.create(
                        model=self.model,
                        temperature=temperature,
                        reasoning_effort="low",
                        max_completion_tokens=2500,
                        **options,
                    )
                    trace(result)
                self.usage.calls += 1
                if result.usage:
                    self.usage.input_tokens += result.usage.prompt_tokens
                    self.usage.output_tokens += result.usage.completion_tokens
                return result.choices[0].message
            except groq.RateLimitError as error:
                wait = float(error.response.headers.get("retry-after") or 2**attempt)
                reason = "Groq rate limit reached. Try again later."
            except (groq.APIConnectionError, groq.InternalServerError) as error:
                wait, reason = 2.0**attempt, f"Groq is unavailable ({type(error).__name__})."
            except groq.BadRequestError as error:
                body = error.body if isinstance(error.body, dict) else {}
                code = (body.get("error") or {}).get("code", "")
                if code not in BROKEN_OUTPUT or attempt >= 2:
                    raise LLMError(
                        f"Groq rejected the request ({code or 'bad request'})"
                    ) from error
                wait, reason = 0.5, "The model kept producing broken output."
                temperature = 0.3  # the same question at 0 tends to break in the same way
            except groq.APIStatusError as error:
                raise LLMError(f"Groq returned error {error.status_code}") from error
            if time.monotonic() + wait > self.deadline:
                raise LLMError(reason)
            time.sleep(wait)
            self.usage.waited_seconds += wait
        raise LLMError(reason)

    def with_tools(self, messages: list[dict], tools: list[dict]) -> Reply:
        message = self._call(messages=messages, tools=tools, tool_choice="auto")
        calls = []
        for call in message.tool_calls or []:
            try:
                arguments = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                arguments = {}
            if not isinstance(arguments, dict):
                arguments = {}
            calls.append({"id": call.id, "name": call.function.name, "arguments": arguments})
        return Reply(message.content or "", calls)

    def structured(self, messages: list[dict], name: str, schema: dict) -> dict:
        message = self._call(
            messages=messages,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": name, "strict": True, "schema": schema},
            },
        )
        try:
            return json.loads(message.content or "")
        except json.JSONDecodeError as error:
            raise LLMError("The model did not return a complete report") from error
