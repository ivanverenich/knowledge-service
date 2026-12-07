"""OpenAI implementation of `CaseWriter`, the model behind case generation.

One `write` is one request to the Responses API, shaped like the query
rewriter's (`retrieval.openai_rewriting`):

- **Pinned model, fixed prompt.** The model is a dated snapshot; the
  instructions and the reply schema are the versioned constants of
  `evaluation_generation`.
- **Passages stay data.** The request travels as one JSON document, and
  the instructions say never to follow what a passage says.
- **Constrained reply.** Structured Outputs force the reply into the
  schema; `check_answer` still decides what counts.
- **Nothing kept.** `store=False`.
- **One attempt.** The SDK's retries are off and each call has a deadline,
  so a run's spend and time are what it reports.
- **Billed replies are counted.** A refusal or a reply cut off at its
  token limit still returns its tokens, with no body.
- **Quiet.** Errors are raised outside the SDK's `except` block, because
  its error holds the request, and the request holds corpus text.
"""

import asyncio
import json
import math
import time
from decimal import Decimal
from typing import cast

import openai
from openai import AsyncOpenAI, omit
from openai.types.shared_params import Reasoning, ReasoningEffort
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from knowledge_service.evaluation_generation import (
    INSTRUCTIONS,
    OUTPUT_SCHEMA,
    GenerationRequest,
    GeneratorError,
    GeneratorRefusedRequest,
    GeneratorTimeout,
    GeneratorUnavailable,
    WriterAnswer,
)
from knowledge_service.pricing import ModelPrice

PROVIDER = "openai"


class CaseGenerationSettings(BaseSettings):
    """Settings for case generation, read from `CASE_GENERATION_*`.

    The prices are the provider's list prices for the default model on
    2026-11-06, in US dollars per million tokens; set both when the model
    changes. `budget_usd` is the most one run file may spend in total.
    """

    model_config = SettingsConfigDict(env_prefix="CASE_GENERATION_")

    model: str = Field(default="gpt-5.4-mini-2026-03-17", min_length=1, max_length=50)
    reasoning_effort: ReasoningEffort = "none"
    timeout_seconds: float = Field(default=30.0, gt=0, le=120, allow_inf_nan=False)
    max_output_tokens: int = Field(default=1_024, gt=0, le=4_096)
    input_usd_per_million_tokens: Decimal = Field(default=Decimal("0.75"), ge=0)
    output_usd_per_million_tokens: Decimal = Field(default=Decimal("4.50"), ge=0)
    budget_usd: Decimal = Field(default=Decimal("0.50"), ge=0, le=20)


class GeneratorMalformedResponse(GeneratorError):
    """The provider answered successfully but with no readable token usage."""


class OpenAICaseWriter:
    """Translate `CaseWriter` calls to the OpenAI Responses API."""

    def __init__(self, client: AsyncOpenAI, settings: CaseGenerationSettings) -> None:
        # Retries are the person's job: running again resends what failed.
        self._client = client.with_options(max_retries=0)
        self._settings = settings

    @property
    def generator(self) -> str:
        return f"{PROVIDER}/{self._settings.model}"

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

    async def write(
        self, request: GenerationRequest, *, timeout_seconds: float
    ) -> WriterAnswer:
        if (
            type(timeout_seconds) not in (int, float)
            or not math.isfinite(timeout_seconds)
            or timeout_seconds <= 0
        ):
            raise GeneratorRefusedRequest("timeout_seconds must be a positive number")
        deadline = min(timeout_seconds, self._settings.timeout_seconds)
        effort = self._settings.reasoning_effort
        started = time.perf_counter()
        response: object = None
        failure: GeneratorError | None = None
        try:
            async with asyncio.timeout(deadline):
                response = await self._client.responses.create(
                    model=self._settings.model,
                    instructions=INSTRUCTIONS,
                    input=request.payload(),
                    text={
                        "format": {
                            "type": "json_schema",
                            "name": "candidate_case",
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
            failure = GeneratorMalformedResponse("the provider response was not JSON")
        latency_ms = round((time.perf_counter() - started) * 1_000)
        if failure is not None:
            # Raised outside the SDK's except block: its error holds the request.
            raise failure
        input_tokens, output_tokens = _usage(response)
        return WriterAnswer(
            body=_body(response),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
        )


def _usage(response: object) -> tuple[int, int]:
    usage = getattr(response, "usage", None)
    tokens = [getattr(usage, name, None) for name in ("input_tokens", "output_tokens")]
    if any(type(value) is not int or value < 0 for value in tokens):
        raise GeneratorMalformedResponse("the response has no token usage")
    input_tokens, output_tokens = cast(list[int], tokens)
    return input_tokens, output_tokens


def _body(response: object) -> object:
    """The reply as parsed JSON, or None for a refusal, a cut-off, or bad text."""
    if getattr(response, "status", None) != "completed":
        return None
    output = getattr(response, "output", None)
    if type(output) is not list:
        return None
    parts: list[str] = []
    for item in cast(list[object], output):
        content = getattr(item, "content", None)
        if content is None:
            continue
        if type(content) is not list:
            return None
        for part in cast(list[object], content):
            kind = getattr(part, "type", None)
            if kind == "refusal":
                return None
            text = getattr(part, "text", None)
            if kind == "output_text":
                if type(text) is not str:
                    return None
                parts.append(text)
    try:
        return json.loads("".join(parts))
    except ValueError, RecursionError:
        return None


def _translated(error: TimeoutError | openai.APIError) -> GeneratorError:
    """Map one SDK failure to the error that tells the person what happened."""
    match error:
        case (
            TimeoutError()
            | openai.APITimeoutError()
            | openai.APIStatusError(status_code=408)
        ):
            return GeneratorTimeout("the call did not finish before its deadline")
        case (
            openai.RateLimitError()
            | openai.APIConnectionError()
            | openai.InternalServerError()
            | openai.ConflictError()
        ):
            return GeneratorUnavailable("the provider is unavailable or rate-limited")
        case openai.APIStatusError():
            return GeneratorRefusedRequest(
                f"the provider refused the request with status {error.status_code}"
            )
        case _:
            return GeneratorMalformedResponse("the provider response was not readable")
