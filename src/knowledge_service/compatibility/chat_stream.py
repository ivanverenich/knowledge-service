"""Streamed chat completions: the native events, told as OpenAI's chunks.

An OpenAI client that sends `stream: true` reads Server-Sent Events of
OpenAI's kind: each event is one `data:` line holding a
`chat.completion.chunk`, and the stream ends with `data: [DONE]`. This
module reads the native event stream (`answering.events`) and writes those
chunks.

What the translation promises:

- **The Answer a native client keeps.** A native client replaces the
  streamed text when the stream abstains or fails; an OpenAI client can
  only add to it. So the text is held until the native stream decides,
  and only then sent: the Answer's text, or the abstention's fixed
  message. Text a native client would throw away never reaches an OpenAI
  client.
- **One framing.** First a chunk with the assistant's role, as soon as
  the native stream starts; then the content; then an empty chunk with
  `finish_reason: "stop"`; then, only when `include_usage` asked for it,
  a chunk with no choices and the billed usage; then `data: [DONE]`.
  Every chunk has the same ID, creation time, and model.
- **A failure is an `error` event.** Once the headers are out, the status
  stays 200, so a failure ends the stream with OpenAI's error body,
  `data: {"error": {...}}`, and no `[DONE]`. OpenAI's client raises it as
  an `APIError`, and a stream without `[DONE]` is never complete.
- **Closed with the native stream.** Closing the chunks closes the native
  events, so the model stops and the record ends as `cancelled`.
- **Its own record of delivery.** The native record ends `completed` once
  the adapter has read the decision, before the held text is written. So
  the adapter logs "chat stream ended" too: `completed` only when the
  client asked for more after `[DONE]`, `failed` after the error event,
  `cancelled` otherwise, with the completion ID and never text.
- **Quiet.** A broken native stream is logged by its type alone.
"""

import logging
from collections.abc import AsyncGenerator, Callable
from typing import Final, Literal

from pydantic import BaseModel

from knowledge_service.answering.events import (
    AnswerEventReader,
    EventName,
    StreamedAnswer,
    StreamOutcome,
)
from knowledge_service.answering.streaming import AnswerStream
from knowledge_service.compatibility.chat import ChatUsage, chat_usage, reply_content
from knowledge_service.compatibility.models import CompatibleError, CompatibleModel
from knowledge_service.language import Language

logger = logging.getLogger(__name__)

# The last event of a complete stream.
DONE: Final = b"data: [DONE]\n\n"


class ChunkChoice(BaseModel):
    """The one choice of a chunk: what to add, and whether it is done."""

    index: Literal[0] = 0
    delta: dict[str, str]
    finish_reason: Literal["stop"] | None = None


class ChatCompletionChunk(BaseModel):
    """OpenAI's `chat.completion.chunk`: one piece of a streamed completion."""

    id: str
    object: Literal["chat.completion.chunk"] = "chat.completion.chunk"
    created: int
    model: str
    choices: list[ChunkChoice]
    usage: ChatUsage | None = None


class ChatChunkStream:
    """The chunks of one streamed completion, read from a native stream.

    Iterate it once, as `EventStreamResponse` does. Closing it closes the
    native stream, also when no chunk was asked for.
    """

    def __init__(
        self,
        events: AnswerStream,
        *,
        completion_id: str,
        model: CompatibleModel,
        created: int,
        include_usage: bool,
        language: Language,
        failed: Callable[[StreamedAnswer | None], CompatibleError],
    ) -> None:
        self._events = events
        self._id = completion_id
        self._model = model.model_id
        self._created = created
        self._include_usage = include_usage
        self._language = language
        self._failed = failed
        self._ended = False
        self._chunks = self._translated()

    def __aiter__(self) -> ChatChunkStream:
        return self

    def headers_sent(self) -> None:
        """Tell the native stream the headers are out, for its record."""
        self._events.headers_sent()

    async def __anext__(self) -> bytes:
        return await anext(self._chunks)

    async def aclose(self) -> None:
        try:
            await self._chunks.aclose()
        finally:
            try:
                await self._events.aclose()
            finally:
                # Closed before its first chunk, the generator never ran.
                self._end("cancelled")

    async def _translated(self) -> AsyncGenerator[bytes]:
        # Set only once the consumer asks for more after the last chunk:
        # only then was it written.
        outcome = "cancelled"
        try:
            reader = AnswerEventReader()
            answer: StreamedAnswer | None = None
            try:
                async for block in self._events:
                    for event in reader.feed(block):
                        if event.name is EventName.METADATA:
                            yield self._chunk({"role": "assistant", "content": ""})
                answer = reader.close()
            except Exception as error:
                # The native stream always ends with a terminal event; one
                # that does not, or that breaks its rules, is the server's.
                logger.error("native answer stream unusable: %s", type(error).__name__)
            if answer is None or answer.outcome is StreamOutcome.FAILED:
                yield _data(self._failed(answer))
                outcome = "failed"
                return
            yield self._chunk({"content": reply_content(answer, self._language)})
            yield self._chunk({}, finish_reason="stop")
            if self._include_usage:
                yield _data(self._completion_chunk([], usage=chat_usage(answer)))
            yield DONE
            outcome = "completed"
        finally:
            self._end(outcome)

    def _end(self, outcome: str) -> None:
        """Log how the client's stream ended, once."""
        if self._ended:
            return
        self._ended = True
        logger.info(
            "chat stream ended",
            extra={"chat_stream": {"completion_id": self._id, "outcome": outcome}},
        )

    def _chunk(
        self, delta: dict[str, str], finish_reason: Literal["stop"] | None = None
    ) -> bytes:
        choice = ChunkChoice(delta=delta, finish_reason=finish_reason)
        return _data(self._completion_chunk([choice]))

    def _completion_chunk(
        self, choices: list[ChunkChoice], usage: ChatUsage | None = None
    ) -> ChatCompletionChunk:
        return ChatCompletionChunk(
            id=self._id,
            created=self._created,
            model=self._model,
            choices=choices,
            usage=usage,
        )


def _data(body: BaseModel) -> bytes:
    """One SSE event: a `data:` line and a blank line.

    JSON escapes every line break, so no text can end the event early.
    """
    return f"data: {body.model_dump_json()}\n\n".encode()
