"""The OpenAI case writer: what it sends, what it reads, how it fails."""

import asyncio
import json
import os
from types import SimpleNamespace
from typing import Any

import httpx2
import openai
import pytest
from openai import AsyncOpenAI
from pydantic import ValidationError

from generation_fakes import MARKER, corpus_passages
from knowledge_service.evaluation_generation import (
    INSTRUCTIONS,
    OUTPUT_SCHEMA,
    DraftCase,
    GenerationRequest,
    GeneratorError,
    GeneratorRefusedRequest,
    GeneratorTimeout,
    GeneratorUnavailable,
    Rejected,
    Rejection,
    Target,
    check_answer,
    plan_requests,
)
from knowledge_service.evaluation_generation_openai import (
    CaseGenerationSettings,
    GeneratorMalformedResponse,
    OpenAICaseWriter,
)
from knowledge_service.language import Language
from openai_stubs import status_error
from ranking_stubs import response_for

REPLY = {
    "question": "Which value does the restart policy use by default?",
    "claims": [{"text": "It is Always.", "passages": [0]}],
    "identifier": "",
    "difficulty": "easy",
}


def a_request() -> GenerationRequest:
    return next(
        request
        for request in plan_requests(
            corpus_passages(), per_target=1, seed=1, hostile=frozenset()
        )
        if request.target is Target.SAME_LANGUAGE
        and request.question_language is Language.ENGLISH
    )


class StubResponses:
    """Replace `AsyncOpenAI.responses`; record every request."""

    def __init__(
        self,
        *,
        response: object = None,
        error: BaseException | None = None,
        block: bool = False,
    ) -> None:
        self._response = response
        self._error = error
        self._block = block
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self._block:
            await asyncio.Event().wait()
        if self._error is not None:
            raise self._error
        if self._response is not None:
            return self._response
        return response_for(json.dumps(REPLY), input_tokens=900, output_tokens=60)


class StubClient:
    """Enough of AsyncOpenAI for the writer; only the configured copy answers."""

    def __init__(self, responses: StubResponses) -> None:
        self._configured = responses
        self.responses: StubResponses | None = None
        self.option_calls: list[dict[str, Any]] = []

    def with_options(self, **options: Any) -> StubClient:
        self.option_calls.append(options)
        copy = StubClient(self._configured)
        copy.responses = self._configured
        return copy


def writer(
    responses: StubResponses, **settings: Any
) -> tuple[OpenAICaseWriter, StubClient]:
    client = StubClient(responses)
    model = OpenAICaseWriter(
        client,  # pyright: ignore[reportArgumentType]
        CaseGenerationSettings(**settings),
    )
    return model, client


async def test_one_call_carries_the_versioned_prompt_and_the_passages_as_data() -> None:
    responses = StubResponses()
    model, client = writer(responses)
    request = a_request()

    answer = await model.write(request, timeout_seconds=10)

    [call] = responses.calls
    assert client.option_calls == [{"max_retries": 0}]
    assert call["instructions"] == INSTRUCTIONS
    assert call["text"]["format"]["schema"] == OUTPUT_SCHEMA
    assert call["text"]["format"]["strict"] is True
    assert call["store"] is False
    assert call["model"] == "gpt-5.4-mini-2026-03-17"
    assert json.loads(call["input"]) == json.loads(request.payload())
    assert (answer.body, answer.input_tokens, answer.output_tokens) == (REPLY, 900, 60)
    assert model.generator == "openai/gpt-5.4-mini-2026-03-17"


@pytest.mark.parametrize(
    "response",
    [
        response_for(None),
        response_for(json.dumps(REPLY)[:20]),
        response_for(json.dumps(REPLY), status="incomplete"),
    ],
    ids=["refusal", "cut-json", "incomplete"],
)
async def test_an_unreadable_reply_is_billed_and_has_no_body(response: object) -> None:
    model, _ = writer(StubResponses(response=response))

    answer = await model.write(a_request(), timeout_seconds=10)

    assert answer.body is None
    assert answer.input_tokens == 120
    assert check_answer(a_request(), answer.body, generator="g/1") == Rejected(
        Rejection.MALFORMED
    )


@pytest.mark.parametrize(
    "usage", [None, SimpleNamespace(input_tokens=-1, output_tokens=3)]
)
async def test_a_reply_without_usage_is_malformed(usage: object) -> None:
    response = SimpleNamespace(status="completed", output=[], usage=usage)
    model, _ = writer(StubResponses(response=response))

    with pytest.raises(GeneratorMalformedResponse, match="no token usage"):
        await model.write(a_request(), timeout_seconds=10)


def _request_error(kind: type[openai.APIConnectionError]) -> BaseException:
    request = httpx2.Request("POST", "https://api.openai.test", json={"t": MARKER})
    return kind(request=request)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (status_error(400, body_text=MARKER), GeneratorRefusedRequest),
        (status_error(401, body_text=MARKER), GeneratorRefusedRequest),
        (status_error(408, body_text=MARKER), GeneratorTimeout),
        (status_error(409, body_text=MARKER), GeneratorUnavailable),
        (status_error(429, body_text=MARKER), GeneratorUnavailable),
        (status_error(500, body_text=MARKER), GeneratorUnavailable),
        (_request_error(openai.APIConnectionError), GeneratorUnavailable),
        (_request_error(openai.APITimeoutError), GeneratorTimeout),
    ],
)
async def test_each_provider_failure_becomes_one_error_without_text(
    error: BaseException, expected: type[GeneratorError]
) -> None:
    model, _ = writer(StubResponses(error=error))

    with pytest.raises(GeneratorError) as raised:
        await model.write(a_request(), timeout_seconds=10)

    assert type(raised.value) is expected
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert MARKER not in str(raised.value)


async def test_a_stalled_provider_times_out_at_the_deadline() -> None:
    model, _ = writer(StubResponses(block=True))

    with pytest.raises(GeneratorTimeout):
        await model.write(a_request(), timeout_seconds=0.05)


@pytest.mark.parametrize("timeout_seconds", [0, -1, float("nan"), float("inf")])
async def test_a_bad_timeout_is_refused_before_sending(timeout_seconds: float) -> None:
    responses = StubResponses()
    model, _ = writer(responses)

    with pytest.raises(GeneratorRefusedRequest):
        await model.write(a_request(), timeout_seconds=timeout_seconds)
    assert responses.calls == []


@pytest.mark.parametrize(
    "setting",
    [
        {"model": ""},
        {"timeout_seconds": 0},
        {"timeout_seconds": 121},
        {"max_output_tokens": 0},
        {"budget_usd": -1},
        {"budget_usd": 21},
    ],
)
def test_settings_refuse_values_that_cannot_work(setting: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        CaseGenerationSettings(**setting)  # pyright: ignore[reportArgumentType]


@pytest.mark.live
async def test_openai_live_reply_passes_the_check() -> None:
    api_key = os.getenv("OPENAI_API_KEY")
    if api_key is None:
        pytest.skip("OPENAI_API_KEY is required for the opt-in live test")
    client = AsyncOpenAI(api_key=api_key)
    try:
        model = OpenAICaseWriter(client, CaseGenerationSettings())
        answer = await model.write(a_request(), timeout_seconds=30)
    finally:
        await client.close()

    result = check_answer(a_request(), answer.body, generator=model.generator)
    assert isinstance(result, DraftCase)
    assert 0 < answer.input_tokens < 5_000
