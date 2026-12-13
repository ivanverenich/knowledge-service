"""The OpenAI judge: what it sends, what it reads, how it fails."""

import asyncio
import json
from typing import Any

import openai
import pytest
from openai.types.responses import Response

from knowledge_service.evaluation_judge import (
    INSTRUCTIONS,
    OUTPUT_SCHEMA,
    Finish,
    JudgeError,
    JudgeInput,
    JudgeMalformedResponse,
    JudgeRefused,
    JudgeRefusedRequest,
    JudgeRequest,
    JudgeTimeout,
    JudgeUnavailable,
    build_request,
)
from knowledge_service.evaluation_judge_openai import JudgeSettings, OpenAIAnswerJudge
from openai_stubs import status_error
from ranking_stubs import response_for
from test_evaluation_judge import GOOD, TEXT, a_case

PINNED = JudgeSettings().model


def a_request() -> JudgeRequest:
    return build_request(
        JudgeInput(
            case=a_case("case-a"),
            answer=f"You get 24 days {TEXT}.",
            evidence=(f"Leave is 24 days {TEXT}.",),
        )
    )


def served(text: str | None, *, model: str = PINNED, **options: Any) -> Response:
    return response_for(text, **options).model_copy(update={"model": model})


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
        return served(json.dumps(GOOD), input_tokens=900, output_tokens=60)


class StubClient:
    """Enough of AsyncOpenAI for the judge; only the configured copy answers."""

    def __init__(self, responses: StubResponses) -> None:
        self._configured = responses
        self.responses: StubResponses | None = None
        self.option_calls: list[dict[str, Any]] = []

    def with_options(self, **options: Any) -> StubClient:
        self.option_calls.append(options)
        copy = StubClient(self._configured)
        copy.responses = self._configured
        return copy


def judge(
    responses: StubResponses, **settings: Any
) -> tuple[OpenAIAnswerJudge, StubClient]:
    client = StubClient(responses)
    model = OpenAIAnswerJudge(
        client,  # pyright: ignore[reportArgumentType]
        JudgeSettings(**settings),
    )
    return model, client


async def test_one_call_carries_the_versioned_prompt_and_the_blinded_input() -> None:
    responses = StubResponses()
    model, client = judge(responses)
    request = a_request()

    answer = await model.judge_answer(request, timeout_seconds=10)

    [call] = responses.calls
    assert client.option_calls == [{"max_retries": 0}]
    assert call["model"] == PINNED
    assert call["instructions"] == INSTRUCTIONS
    assert call["input"] == request.payload()
    assert call["text"]["format"]["strict"] is True
    assert call["text"]["format"]["schema"] == OUTPUT_SCHEMA
    assert call["store"] is False
    assert answer.finish is Finish.COMPLETED
    assert answer.raw == json.dumps(GOOD)
    assert (answer.input_tokens, answer.output_tokens) == (900, 60)
    assert model.judge == f"openai/{PINNED}/effort-none/max-output-1024"


async def test_the_served_model_is_reported_for_drift_checks() -> None:
    responses = StubResponses(response=served(json.dumps(GOOD), model="gpt-latest"))
    model, _ = judge(responses)

    answer = await model.judge_answer(a_request(), timeout_seconds=10)

    assert answer.served_model == "gpt-latest"
    assert model.model == PINNED


async def test_a_refusal_has_no_text_and_keeps_its_usage() -> None:
    responses = StubResponses(response=served(None, output_tokens=5))
    model, _ = judge(responses)

    answer = await model.judge_answer(a_request(), timeout_seconds=10)

    assert (answer.finish, answer.raw, answer.output_tokens) == (
        Finish.REFUSED,
        None,
        5,
    )


async def test_a_reply_cut_off_at_its_token_limit_is_incomplete() -> None:
    responses = StubResponses(response=served('{"reason": "', status="incomplete"))
    model, _ = judge(responses)

    answer = await model.judge_answer(a_request(), timeout_seconds=10)

    assert (answer.finish, answer.raw) == (Finish.INCOMPLETE, None)


async def test_a_call_past_its_deadline_is_a_timeout() -> None:
    model, _ = judge(StubResponses(block=True), timeout_seconds=0.01)

    with pytest.raises(JudgeTimeout):
        await model.judge_answer(a_request(), timeout_seconds=10)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (408, JudgeTimeout),
        (409, JudgeUnavailable),
        (429, JudgeUnavailable),
        (500, JudgeUnavailable),
        (400, JudgeRefusedRequest),
        (401, JudgeRefusedRequest),
    ],
)
async def test_provider_errors_are_translated_and_carry_no_text(
    status: int, expected: type[JudgeError]
) -> None:
    error = status_error(status, body_text=TEXT)
    model, _ = judge(StubResponses(error=error))

    with pytest.raises(expected) as raised:
        await model.judge_answer(a_request(), timeout_seconds=10)

    assert TEXT not in str(raised.value)
    # Raised outside the SDK's except block: no chained request.
    assert raised.value.__context__ is None


async def test_a_connection_error_is_unavailable() -> None:
    error = openai.APIConnectionError(request=status_error(500).request)
    model, _ = judge(StubResponses(error=error))

    with pytest.raises(JudgeUnavailable):
        await model.judge_answer(a_request(), timeout_seconds=10)


@pytest.mark.parametrize(
    "update",
    [{"usage": None}, {"model": ""}],
)
async def test_a_reply_without_usage_or_model_is_malformed(
    update: dict[str, object],
) -> None:
    response = served(json.dumps(GOOD)).model_copy(update=update)
    model, _ = judge(StubResponses(response=response))

    with pytest.raises(JudgeMalformedResponse):
        await model.judge_answer(a_request(), timeout_seconds=10)


@pytest.mark.parametrize("seconds", [0, -1, float("nan"), float("inf"), "5"])
async def test_a_bad_deadline_is_refused_before_the_call(seconds: Any) -> None:
    responses = StubResponses()
    model, _ = judge(responses)

    with pytest.raises(JudgeRefused):
        await model.judge_answer(a_request(), timeout_seconds=seconds)

    assert responses.calls == []


def test_every_setting_that_changes_a_verdict_is_in_the_identity() -> None:
    base, _ = judge(StubResponses())
    effort, _ = judge(StubResponses(), reasoning_effort="high")
    longer, _ = judge(StubResponses(), max_output_tokens=2_048)
    slower, _ = judge(StubResponses(), timeout_seconds=60)

    assert len({base.judge, effort.judge, longer.judge}) == 3
    # A deadline changes when a call gives up, not what a reply says.
    assert slower.judge == base.judge
