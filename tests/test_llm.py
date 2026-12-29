"""The Groq client, with Groq replaced by a stand-in that fails on purpose."""

from types import SimpleNamespace

import groq
import httpx
import pytest
from aml_agent.llm import GroqLLM, LLMError, Usage

ANSWER = SimpleNamespace(
    choices=[SimpleNamespace(message=SimpleNamespace(content="DONE", tool_calls=None))],
    usage=SimpleNamespace(prompt_tokens=10, completion_tokens=2),
)


def broken(code: str) -> groq.BadRequestError:
    response = httpx.Response(400, request=httpx.Request("POST", "https://groq.test"))
    return groq.BadRequestError("bad", response=response, body={"error": {"code": code}})


@pytest.fixture
def make_llm(monkeypatch):
    monkeypatch.setattr("aml_agent.llm.time.sleep", lambda _seconds: None)

    def make(*answers):
        answers, seen = list(answers), []

        def create(**options):
            seen.append(options["temperature"])
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        llm = GroqLLM.__new__(GroqLLM)
        llm.model, llm.usage, llm.deadline = "test", Usage(), float("inf")
        completions = SimpleNamespace(create=create)
        llm.client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
        return llm, seen

    return make


@pytest.mark.parametrize("code", ["tool_use_failed", "json_validate_failed", "output_parse_failed"])
def test_unreadable_answers_are_asked_again(make_llm, code):
    llm, temperatures = make_llm(broken(code), ANSWER)
    assert llm.with_tools([], []).text == "DONE"
    assert temperatures == [0.0, 0.3] and llm.usage.calls == 1


def test_it_gives_up_after_three_unreadable_answers(make_llm):
    llm, temperatures = make_llm(*[broken("output_parse_failed")] * 3)
    with pytest.raises(LLMError, match="output_parse_failed"):
        llm.with_tools([], [])
    assert len(temperatures) == 3


def test_other_bad_requests_are_not_repeated(make_llm):
    llm, temperatures = make_llm(broken("context_length_exceeded"), ANSWER)
    with pytest.raises(LLMError, match="context_length_exceeded"):
        llm.with_tools([], [])
    assert len(temperatures) == 1
