"""OpenAI implementation of `AnswerJudge`, the model behind the judge.

One `judge_answer` is one request to the Responses API, shaped like the
case writer's (`evaluation_generation_openai`):

- **Pinned model, fixed prompt.** The model is a dated snapshot; the
  instructions and the reply schema are the versioned constants of
  `evaluation_judge`.
- **Constrained reply.** Structured Outputs force the reply into the
  schema; `check_verdict` still decides what counts.
- **Who served it.** The reply's `model` field is returned as
  `served_model`, so the run can refuse a reply from another model.
- **Nothing kept by the provider.** `store=False`.
- **One attempt per call.** The SDK's retries are off and each call has a
  deadline; `judge_answers` owns the retries and counts every attempt.
- **Billed replies are counted.** A refusal or a reply cut off at its
  token limit still returns its tokens, with no text.
- **Quiet.** Errors are raised outside the SDK's `except` block, because
  its error holds the request, and the request holds the Answer and
  Evidence text.
"""

import asyncio
import math
import time
from decimal import Decimal
from typing import cast

import openai
from openai import AsyncOpenAI, omit
from openai.types.shared_params import Reasoning, ReasoningEffort
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from knowledge_service.evaluation_judge import (
    INSTRUCTIONS,
    OUTPUT_SCHEMA,
    Finish,
    JudgeAnswer,
    JudgeError,
    JudgeMalformedResponse,
    JudgeRefused,
    JudgeRefusedRequest,
    JudgeRequest,
    JudgeTimeout,
    JudgeUnavailable,
)
from knowledge_service.pricing import ModelPrice

PROVIDER = "openai"


class JudgeSettings(BaseSettings):
    """Settings for the answer judge, read from `ANSWER_JUDGE_*`.

    The prices are the provider's list prices for the default model on
    2026-11-06, in US dollars per million tokens; set both when the model
    changes. `budget_usd` is the most one run file may spend in total.
    """

    model_config = SettingsConfigDict(env_prefix="ANSWER_JUDGE_")

    model: str = Field(default="gpt-5.4-mini-2026-03-17", min_length=1, max_length=50)
    reasoning_effort: ReasoningEffort = "none"
    timeout_seconds: float = Field(default=30.0, gt=0, le=120, allow_inf_nan=False)
    max_output_tokens: int = Field(default=1_024, gt=0, le=4_096)
    input_usd_per_million_tokens: Decimal = Field(default=Decimal("0.75"), ge=0)
    output_usd_per_million_tokens: Decimal = Field(default=Decimal("4.50"), ge=0)
    budget_usd: Decimal = Field(default=Decimal("0.50"), ge=0, le=20)
    max_attempts: int = Field(default=3, ge=1, le=5)


class OpenAIAnswerJudge:
    """Translate `AnswerJudge` calls to the OpenAI Responses API."""

    def __init__(self, client: AsyncOpenAI, settings: JudgeSettings) -> None:
        # Retries belong to judge_answers, which counts every attempt.
        self._client = client.with_options(max_retries=0)
        self._settings = settings

    @property
    def judge(self) -> str:
        # Every setting that can change a verdict is part of the identity.
        settings = self._settings
        return (
            f"{PROVIDER}/{settings.model}"
            f"/effort-{settings.reasoning_effort or 'default'}"
            f"/max-output-{settings.max_output_tokens}"
        )

    @property
    def model(self) -> str:
        return self._settings.model

    @property
    def price(self) -> ModelPrice:
        return ModelPrice(
            price_id=self._settings.model,
            input_usd_per_million_tokens=self._settings.input_usd_per_million_tokens,
            output_usd_per_million_tokens=self._settings.output_usd_per_million_tokens,
        )

    @property
    def max_output_tokens(self) -> int:
        return self._settings.max_output_tokens

    async def judge_answer(
        self, request: JudgeRequest, *, timeout_seconds: float
    ) -> JudgeAnswer:
        if type(timeout_seconds) not in (int, float) or not (
            0 < timeout_seconds < math.inf
        ):
            raise JudgeRefused("timeout_seconds must be a positive number")
        deadline = min(timeout_seconds, self._settings.timeout_seconds)
        effort = self._settings.reasoning_effort
        started = time.perf_counter()
        response: object = None
        failure: JudgeError | None = None
        try:
            async with asyncio.timeout(deadline):
                response = await self._client.responses.create(
                    model=self._settings.model,
                    instructions=INSTRUCTIONS,
                    input=request.payload(),
                    text={
                        "format": {
                            "type": "json_schema",
                            "name": "answer_verdict",
                            "strict": True,
                            "schema": OUTPUT_SCHEMA,
                        }
                    },
                    max_output_tokens=self._settings.max_output_tokens,
                    store=False,
                    timeout=deadline,
                    reasoning=omit if effort is None else Reasoning(effort=effort),
                )
        except (TimeoutError, openai.APIError) as error:
            failure = _translated(error)
        except ValueError:
            failure = JudgeMalformedResponse("the provider response was not JSON")
        latency_ms = round((time.perf_counter() - started) * 1_000)
        if failure is not None:
            # Raised outside the SDK's except block: its error holds the request.
            raise failure
        served_model = getattr(response, "model", None)
        if type(served_model) is not str or not served_model:
            raise JudgeMalformedResponse("the response names no model")
        input_tokens, output_tokens = _usage(response)
        finish, raw = _reply(response)
        return JudgeAnswer(
            raw=raw,
            finish=finish,
            served_model=served_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
        )


def _usage(response: object) -> tuple[int, int]:
    usage = getattr(response, "usage", None)
    tokens = [getattr(usage, name, None) for name in ("input_tokens", "output_tokens")]
    if any(type(value) is not int or value < 0 for value in tokens):
        raise JudgeMalformedResponse("the response has no token usage")
    input_tokens, output_tokens = cast(list[int], tokens)
    return input_tokens, output_tokens


def _reply(response: object) -> tuple[Finish, str | None]:
    """How the reply ended, and its text when it completed."""
    if getattr(response, "status", None) != "completed":
        return Finish.INCOMPLETE, None
    output = getattr(response, "output", None)
    if type(output) is not list:
        return Finish.INCOMPLETE, None
    parts: list[str] = []
    for item in cast(list[object], output):
        content = getattr(item, "content", None)
        if content is None:
            continue
        if type(content) is not list:
            return Finish.INCOMPLETE, None
        for part in cast(list[object], content):
            kind = getattr(part, "type", None)
            if kind == "refusal":
                return Finish.REFUSED, None
            text = getattr(part, "text", None)
            if kind == "output_text":
                if type(text) is not str:
                    return Finish.INCOMPLETE, None
                parts.append(text)
    return Finish.COMPLETED, "".join(parts)


def _translated(error: TimeoutError | openai.APIError) -> JudgeError:
    """Map one SDK failure to the error that tells the run what to do."""
    match error:
        case (
            TimeoutError()
            | openai.APITimeoutError()
            | openai.APIStatusError(status_code=408)
        ):
            return JudgeTimeout("the call did not finish before its deadline")
        case (
            openai.RateLimitError()
            | openai.APIConnectionError()
            | openai.InternalServerError()
            | openai.ConflictError()
        ):
            return JudgeUnavailable("the provider is unavailable or rate-limited")
        case openai.APIStatusError():
            return JudgeRefusedRequest(
                f"the provider refused the request with status {error.status_code}"
            )
        case _:
            return JudgeMalformedResponse("the provider response was not readable")
