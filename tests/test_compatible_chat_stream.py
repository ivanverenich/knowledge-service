"""Streamed chat completions, read by a strict client and by OpenAI's own.

`strict_reply` reads the bytes as the protocol allows them and nothing
else: one `data:` line per event, chunks of one completion in order, and
`[DONE]` or an error at the end. Every test compares what it rebuilds with
what a native client rebuilds from the same native stream.
"""

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import openai
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from evidence_fakes import MARKER
from knowledge_service.answering.abstention import AbstentionReason, EvidenceSignals
from knowledge_service.answering.events import (
    AnswerEventReader,
    AnswerEventWriter,
    StreamedAnswer,
    StreamOutcome,
)
from knowledge_service.answering.evidence import build_evidence
from knowledge_service.answering.prompt import has_visible_text
from knowledge_service.answering.streaming import FoundEvidence
from knowledge_service.app import chat_stream_error
from knowledge_service.compatibility.chat import completion_id, reply_content
from knowledge_service.compatibility.chat_stream import ChatChunkStream
from knowledge_service.compatibility.citations import with_sources
from knowledge_service.compatibility.models import CompatibleModel
from knowledge_service.errors import FailureKind
from knowledge_service.language import Language
from knowledge_service.model import ChatModelRateLimited
from test_answer_events import (
    ANSWER as ANSWERED,
)
from test_answer_events import (
    CITATIONS,
    UNSUPPORTED,
    answer_stream,
)
from test_answer_events import (
    REQUEST_ID as NATIVE_REQUEST_ID,
)
from test_answer_events import (
    USAGE as NATIVE_USAGE,
)
from test_compatible_chat import (
    ANSWERED_REPLY,
    ASK,
    REQUEST_ID,
    Asked,
    Recording,
    app_with,
    error_of,
    post,
    raw_scope,
    sdk,
)
from test_streaming import ANSWER, QUESTION, READER, USAGE, reply_json, streamer

CREATED = 1_800_000_000
STREAM = {**ASK, "stream": True}
WITH_USAGE = {**STREAM, "stream_options": {"include_usage": True}}


# --- A strict client -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StrictReply:
    """What a strict client rebuilt from the bytes of one stream."""

    completion_id: str | None
    content: str
    finish_reason: str | None
    usage: dict[str, Any] | None
    error: dict[str, Any] | None
    done: bool


def _no_constant(name: str) -> object:
    raise AssertionError(f"not JSON: {name}")


def strict_reply(raw: bytes) -> StrictReply:
    """The reply in `raw`, after checking every rule of the framing."""
    text = raw.decode("utf-8")
    assert "\r" not in text
    assert text.endswith("\n\n")
    payloads: list[str] = []
    for event in text[:-2].split("\n\n"):
        # One `data:` line per event: JSON escapes every line break.
        assert "\n" not in event
        assert event.startswith("data: ")
        payloads.append(event.removeprefix("data: "))
    done = payloads[-1] == "[DONE]"
    if done:
        payloads.pop()
    assert "[DONE]" not in payloads
    bodies: list[dict[str, Any]] = [
        json.loads(payload, parse_constant=_no_constant) for payload in payloads
    ]
    error: dict[str, Any] | None = None
    if bodies and "error" in bodies[-1]:
        last = bodies.pop()
        assert list(last) == ["error"]
        assert not done
        detail: dict[str, Any] = last["error"]
        assert set(detail) == {"message", "type", "param", "code"}
        error = detail
    assert done or error is not None
    # The first chunk names the role, before any content.
    first = bodies[0]
    assert first["choices"] == [
        {
            "index": 0,
            "delta": {"role": "assistant", "content": ""},
            "finish_reason": None,
        }
    ]
    content: list[str] = []
    finish_reason: str | None = None
    usage: dict[str, Any] | None = None
    for index, body in enumerate(bodies):
        assert list(body) == ["id", "object", "created", "model", "choices", "usage"]
        assert body["object"] == "chat.completion.chunk"
        assert (body["id"], body["created"], body["model"]) == (
            first["id"],
            first["created"],
            first["model"],
        )
        assert usage is None  # the usage chunk is the last chunk
        if index == 0:
            assert body["usage"] is None
            continue
        if body["choices"] == []:
            assert finish_reason == "stop"
            usage = body["usage"]
            assert usage is not None
            assert set(usage) == {"prompt_tokens", "completion_tokens", "total_tokens"}
            continue
        assert finish_reason is None
        assert body["usage"] is None
        [choice] = body["choices"]
        if choice["finish_reason"] is None:
            assert list(choice) == ["index", "delta", "finish_reason"]
            assert choice["index"] == 0
            assert list(choice["delta"]) == ["content"]
            content.append(choice["delta"]["content"])
        else:
            assert choice == {"index": 0, "delta": {}, "finish_reason": "stop"}
            finish_reason = "stop"
    if done:
        assert finish_reason == "stop"
    return StrictReply(
        completion_id=first["id"],
        content="".join(content),
        finish_reason=finish_reason,
        usage=usage,
        error=error,
        done=done,
    )


# --- The translation, over native streams written by the native writer ----------------


class NativeEvents:
    """A native stream of fixed blocks that records how it was used."""

    def __init__(self, blocks: list[bytes]) -> None:
        self.blocks = list(blocks)
        self.closed = False
        self.headers = False

    def __aiter__(self) -> NativeEvents:
        return self

    async def __anext__(self) -> bytes:
        if not self.blocks:
            raise StopAsyncIteration
        return self.blocks.pop(0)

    def headers_sent(self) -> None:
        self.headers = True

    async def aclose(self) -> None:
        self.closed = True


def chunk_stream(
    events: NativeEvents, *, include_usage: bool = False
) -> ChatChunkStream:
    return ChatChunkStream(
        events,  # type: ignore[arg-type]
        completion_id=completion_id(NATIVE_REQUEST_ID),
        model=CompatibleModel(),
        created=CREATED,
        include_usage=include_usage,
        language=Language.ENGLISH,
        failed=chat_stream_error,
    )


async def translated(blocks: list[bytes], *, include_usage: bool = False) -> bytes:
    stream = chunk_stream(NativeEvents(blocks), include_usage=include_usage)
    try:
        return b"".join([chunk async for chunk in stream])
    finally:
        await stream.aclose()


def native(blocks: list[bytes]) -> StreamedAnswer:
    reader = AnswerEventReader()
    for block in blocks:
        reader.feed(block)
    return reader.close()


async def test_a_strict_client_rebuilds_the_native_answer() -> None:
    blocks = answer_stream()

    reply = strict_reply(await translated(blocks))

    assert reply.content == reply_content(native(blocks), Language.ENGLISH)
    assert reply.content.startswith(native(blocks).text + "\n\n**Sources**\n\n1. ")
    assert (reply.finish_reason, reply.done) == ("stop", True)
    assert reply.completion_id == f"chatcmpl-{NATIVE_REQUEST_ID.hex}"
    assert reply.usage is None


@settings(max_examples=200, deadline=None)
@given(st.lists(st.text(min_size=1, max_size=40), min_size=1, max_size=8))
async def test_any_answer_text_is_rebuilt_exactly(deltas: list[str]) -> None:
    # Line breaks, `data:`, `[DONE]`, quotes: whatever the text holds.
    assume(has_visible_text("".join(deltas)))
    blocks = answer_stream(*deltas)

    reply = strict_reply(await translated(blocks))

    answer = native(blocks)
    assert answer.text == "".join(deltas)
    assert reply.content == with_sources(
        answer.text, answer.citations, Language.ENGLISH
    )


async def test_text_that_looks_like_framing_stays_inside_its_chunk() -> None:
    text = 'Ends here.\n\ndata: [DONE]\n\ndata: {"error":{}}\r\n'
    blocks = answer_stream(text)

    raw = await translated(blocks)

    assert strict_reply(raw).content == reply_content(native(blocks), Language.ENGLISH)
    assert strict_reply(raw).content.startswith(text)
    # Only one `[DONE]` is an event of its own: the text's is escaped JSON.
    assert raw.count(b"\ndata: [DONE]\n") == 1


@settings(max_examples=100, deadline=None)
@given(st.lists(st.text(min_size=1, max_size=40), max_size=5))
async def test_text_a_native_client_replaces_is_never_sent(before: list[str]) -> None:
    writer = AnswerEventWriter(NATIVE_REQUEST_ID)
    blocks = [writer.metadata()]
    blocks += [writer.text_delta(text) for text in [*before, MARKER]]
    blocks += [writer.usage(NATIVE_USAGE)]
    blocks += [writer.completion(UNSUPPORTED, Language.ENGLISH)]

    raw = await translated(blocks)

    assert MARKER.encode() not in raw
    reply = strict_reply(raw)
    assert reply.content == reply_content(native(blocks), Language.ENGLISH)
    assert "**Sources**" not in reply.content
    assert reply.finish_reason == "stop"


async def test_an_error_after_text_sends_no_text_and_no_done() -> None:
    writer = AnswerEventWriter(NATIVE_REQUEST_ID)
    blocks = [
        writer.metadata(),
        writer.text_delta(MARKER),
        writer.citation(CITATIONS[0]),
        writer.usage(NATIVE_USAGE),
        writer.error(FailureKind.DEPENDENCY),
    ]

    raw = await translated(blocks)

    assert MARKER.encode() not in raw
    reply = strict_reply(raw)
    assert (reply.content, reply.done, reply.finish_reason) == ("", False, None)
    assert reply.error == {
        "message": "A required service is unavailable",
        "type": "server_error",
        "param": None,
        "code": "dependency_unavailable",
    }


async def test_a_native_stream_cut_off_ends_in_an_internal_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    blocks = answer_stream(MARKER)[:-1]  # no terminal event

    reply = strict_reply(await translated(blocks))

    assert reply.error is not None
    assert reply.error["code"] == "internal_error"
    assert not reply.done
    assert MARKER not in caplog.text


async def test_a_native_stream_that_breaks_its_rules_ends_in_an_internal_error() -> (
    None
):
    blocks = answer_stream()
    blocks[2], blocks[3] = blocks[3], blocks[2]  # a gap in the event IDs

    reply = strict_reply(await translated(blocks))

    assert reply.error is not None
    assert reply.error["code"] == "internal_error"


async def test_the_usage_chunk_comes_last_only_when_asked_for() -> None:
    blocks = answer_stream()

    asked = strict_reply(await translated(blocks, include_usage=True))
    not_asked = strict_reply(await translated(blocks))

    assert asked.usage == {
        "prompt_tokens": NATIVE_USAGE.input_tokens,
        "completion_tokens": NATIVE_USAGE.output_tokens,
        "total_tokens": NATIVE_USAGE.total_tokens,
    }
    assert not_asked.usage is None


async def test_closing_the_chunks_closes_the_native_stream() -> None:
    events = NativeEvents(answer_stream())
    stream = chunk_stream(events)

    await anext(stream)
    await stream.aclose()

    assert events.closed


async def test_closing_before_any_chunk_still_closes_the_native_stream() -> None:
    events = NativeEvents(answer_stream())

    await chunk_stream(events).aclose()

    assert events.closed


def test_the_headers_reach_the_native_record() -> None:
    events = NativeEvents([])

    chunk_stream(events).headers_sent()

    assert events.headers


def test_the_answer_used_by_the_writer_is_an_answer() -> None:
    # Guards the fixture: `answer_stream` ends with a decision to answer.
    assert native(answer_stream()).outcome is StreamOutcome.ANSWERED
    assert ANSWERED.reason is None


# --- The route, over the real native workflow ---------------------------------------


async def native_answer(**options: Any) -> StreamedAnswer:
    """What a native client rebuilds from the same fakes."""
    answering = streamer(Recording(**options))
    events = await answering.open(QUESTION, reader=READER, request_id=UUID(REQUEST_ID))
    reader = AnswerEventReader()
    async for block in events:
        reader.feed(block)
    return reader.close()


async def test_openais_client_streams_the_answer() -> None:
    client = sdk(app_with(), "user-token")

    stream = await client.chat.completions.create(
        model="knowledge-base",
        messages=[{"role": "user", "content": QUESTION.text}],
        stream=True,
        stream_options={"include_usage": True},
    )
    parts = [chunk async for chunk in stream]

    content = "".join(
        chunk.choices[0].delta.content or "" for chunk in parts if chunk.choices
    )
    assert content == ANSWERED_REPLY
    assert [c.choices[0].finish_reason for c in parts if c.choices][-1] == "stop"
    assert parts[-1].choices == []
    assert parts[-1].usage is not None
    assert parts[-1].usage.total_tokens == USAGE.total_tokens
    assert {chunk.id for chunk in parts} == {parts[0].id}


async def test_the_stream_is_server_sent_events_named_for_the_request() -> None:
    response = await post(app_with(), STREAM, headers={"X-Request-ID": REQUEST_ID})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-request-id"] == REQUEST_ID
    reply = strict_reply(response.content)
    assert reply.completion_id == f"chatcmpl-{UUID(REQUEST_ID).hex}"
    assert reply.content == ANSWERED_REPLY


async def test_a_stream_lists_the_sources_in_the_language_of_the_question() -> None:
    body = {
        **STREAM,
        "messages": [{"role": "user", "content": "Скільки днів відпустки?"}],
    }

    response = await post(app_with(), body)

    assert response.status_code == 200
    reply = strict_reply(response.content)
    assert reply.content == ANSWERED_REPLY.replace("**Sources**", "**Джерела**")


async def test_an_answer_withdrawn_after_its_text_streams_only_the_message() -> None:
    # The model's text streams natively, then the policy finds it unsupported.
    final = reply_json(f"You get 99 days and a car. {MARKER}")
    expected = await native_answer(final=final)

    response = await post(app_with(model=Recording(final=final)), WITH_USAGE)

    assert expected.outcome is StreamOutcome.ABSTAINED
    assert expected.reason is AbstentionReason.UNSUPPORTED
    assert MARKER not in response.text
    reply = strict_reply(response.content)
    assert reply.content == reply_content(expected, Language.ENGLISH)
    assert reply.usage is not None
    assert reply.usage["total_tokens"] == USAGE.total_tokens


async def test_a_strict_client_and_a_native_client_rebuild_the_same_answer() -> None:
    expected = await native_answer()

    response = await post(app_with(), WITH_USAGE)

    reply = strict_reply(response.content)
    assert reply.content == reply_content(expected, Language.ENGLISH) == ANSWERED_REPLY
    assert expected.usage is not None
    assert reply.usage == {
        "prompt_tokens": expected.usage.input_tokens,
        "completion_tokens": expected.usage.output_tokens,
        "total_tokens": expected.usage.total_tokens,
    }


async def test_an_abstention_without_the_model_has_zero_usage() -> None:
    empty = Asked(FoundEvidence(build_evidence([]), EvidenceSignals(0, None, None)))
    model = Recording()

    response = await post(app_with(model=model, source=empty), WITH_USAGE)

    reply = strict_reply(response.content)
    assert reply.content  # the fixed message of an empty search
    assert reply.usage == {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }
    assert model.prompts == []


async def test_a_failure_after_the_headers_is_an_error_event() -> None:
    model = Recording(error=ChatModelRateLimited("slow down"))

    response = await post(app_with(model=model), STREAM)

    assert response.status_code == 200
    assert "slow down" not in response.text
    reply = strict_reply(response.content)
    assert reply.error == {
        "message": "Service capacity was exceeded",
        "type": "rate_limit_error",
        "param": None,
        "code": "capacity_exceeded",
    }
    assert (reply.content, reply.done) == ("", False)


async def test_openais_client_raises_the_error_event() -> None:
    model = Recording(error=ChatModelRateLimited("slow down"))
    client = sdk(app_with(model=model), "user-token")

    stream = await client.chat.completions.create(
        model="knowledge-base",
        messages=[{"role": "user", "content": QUESTION.text}],
        stream=True,
    )
    with pytest.raises(openai.APIError) as raised:
        async for _chunk in stream:
            pass

    assert raised.value.code == "capacity_exceeded"


async def test_a_failure_before_the_stream_is_still_an_http_error() -> None:
    source = Asked(error=ConnectionError("search is down"))

    response = await post(app_with(source=source), STREAM)

    assert response.status_code >= 500
    assert error_of(response)["type"] == "server_error"
    assert "search is down" not in response.text


@pytest.mark.parametrize(
    ("body", "code", "param"),
    [
        (
            {**ASK, "stream_options": {"include_usage": True}},
            "invalid_request",
            "stream_options",
        ),
        (
            {**ASK, "stream": False, "stream_options": {"include_usage": True}},
            "invalid_request",
            "stream_options",
        ),
        (
            {**STREAM, "stream_options": {"include_obfuscation": True}},
            "unsupported_parameter",
            "stream_options",
        ),
        (
            {**STREAM, "stream_options": {"include_usage": "yes"}},
            "invalid_request",
            "stream_options",
        ),
        ({**ASK, "stream": "true"}, "invalid_request", "stream"),
    ],
)
async def test_stream_options_are_checked_before_anything_runs(
    body: dict[str, Any], code: str, param: str
) -> None:
    source = Asked()

    response = await post(app_with(source=source), body)

    assert response.status_code == 400
    error = error_of(response)
    assert (error["code"], error["param"]) == (code, param)
    assert source.questions == []


async def test_streaming_with_empty_options_streams_without_usage() -> None:
    response = await post(app_with(), {**STREAM, "stream_options": {}})

    reply = strict_reply(response.content)
    assert (reply.content, reply.usage) == (ANSWERED_REPLY, None)


async def test_a_client_that_leaves_mid_answer_closes_the_model(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    model = Recording(hold=2)
    body = json.dumps(STREAM).encode()
    parts = [{"type": "http.request", "body": body, "more_body": False}]
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        if parts:
            return parts.pop(0)
        # The client leaves while the model is still writing.
        await model.waiting.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await asyncio.wait_for(
        app_with(model=model)(raw_scope([]), receive, send), timeout=2
    )

    assert sent[0]["status"] == 200
    written = b"".join(m.get("body", b"") for m in sent[1:])
    assert b"[DONE]" not in written
    assert model.closed
    (ended,) = [r for r in caplog.records if r.getMessage() == "answer stream ended"]
    assert ended.answer_stream["outcome"] == "cancelled"  # type: ignore[attr-defined]


async def test_a_client_that_leaves_before_the_stream_is_a_499() -> None:
    source, model = Asked(wait=True), Recording()
    body = json.dumps(STREAM).encode()
    parts = [{"type": "http.request", "body": body, "more_body": False}]
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        if parts:
            return parts.pop(0)
        await asyncio.sleep(0.05)
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await asyncio.wait_for(
        app_with(model=model, source=source)(raw_scope([]), receive, send), timeout=2
    )

    assert sent[0]["status"] == 499
    assert source.cancelled
    assert model.prompts == []


async def test_a_streamed_request_without_answering_is_a_503() -> None:
    response = await post(app_with(answering=False), STREAM)

    assert response.status_code == 503
    assert error_of(response)["code"] == "answering_unavailable"


async def test_the_raw_bytes_are_utf_8_without_ascii_escapes() -> None:
    blocks = answer_stream("Кожен працівник ", "отримує 24 дні.")

    raw = await translated(blocks)

    assert "Кожен працівник".encode() in raw


# --- The adapter's own record of delivery --------------------------------------------


def chat_record(caplog: pytest.LogCaptureFixture) -> dict[str, Any]:
    (record,) = [r for r in caplog.records if r.getMessage() == "chat stream ended"]
    return record.chat_stream  # type: ignore[attr-defined, no-any-return]


@pytest.mark.parametrize(
    ("blocks", "outcome"),
    [
        (answer_stream(), "completed"),
        (answer_stream()[:-1], "failed"),
    ],
    ids=["done", "error"],
)
async def test_the_record_says_how_the_stream_ended(
    blocks: list[bytes], outcome: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    await translated(blocks)

    assert chat_record(caplog) == {
        "completion_id": f"chatcmpl-{NATIVE_REQUEST_ID.hex}",
        "outcome": outcome,
    }


# Role, content, finish, `[DONE]`: closed after reading 0, 1, or all 4.
@pytest.mark.parametrize("read", [0, 1, 4])
async def test_a_stream_closed_before_its_end_is_recorded_cancelled(
    read: int, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    stream = chunk_stream(NativeEvents(answer_stream()))

    # Even after `[DONE]` was handed over: nobody asked for more.
    for _ in range(read):
        await anext(stream)
    await stream.aclose()

    assert chat_record(caplog)["outcome"] == "cancelled"


async def test_a_client_that_leaves_while_the_answer_is_written_is_cancelled(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    parts = [
        {
            "type": "http.request",
            "body": json.dumps(STREAM).encode(),
            "more_body": False,
        }
    ]
    sent: list[dict[str, Any]] = []
    stuck = asyncio.Event()

    async def receive() -> dict[str, Any]:
        if parts:
            return parts.pop(0)
        await stuck.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        if b'"content":"Every' in message.get("body", b""):
            # A slow client: the held Answer never finishes writing.
            stuck.set()
            await asyncio.Event().wait()
        sent.append(message)

    await asyncio.wait_for(app_with()(raw_scope([]), receive, send), timeout=5)

    assert ANSWER.encode() not in b"".join(m.get("body", b"") for m in sent[1:])
    assert chat_record(caplog)["outcome"] == "cancelled"
