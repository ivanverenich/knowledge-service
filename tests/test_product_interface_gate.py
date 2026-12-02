"""The M09 gate: one workflow behind both transports; a native-only field.

The native `metadata` event now names the `language` picked for the Question.
These tests hold three promises: both transports open the same native
workflow once per request; the field reaches a native client and changes
nothing an OpenAI client receives; and every stream written before it still
reads.
"""

import json
import logging
from typing import Any
from uuid import UUID

import httpx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from knowledge_service.access import AuthorizationContext
from knowledge_service.answering.events import (
    AnswerEventReader,
    AnswerEventWriter,
    InvalidEventStream,
    StreamDefect,
    StreamOutcome,
)
from knowledge_service.answering.streaming import AnswerStream, AnswerStreamer
from knowledge_service.app import create_app
from knowledge_service.compatibility.chat import chat_completion, completion_id
from knowledge_service.compatibility.models import CompatibleModel
from knowledge_service.contracts import Question
from knowledge_service.identity.context import Authenticator
from knowledge_service.language import Language
from test_answer_events import REQUEST_ID, answer_stream, blocks, read, refused
from test_authorization_context import POLICY, Verifier
from test_compatible_chat import ASK, TOKENS, Recording, post
from test_compatible_chat_stream import (
    CREATED,
    NativeEvents,
    chunk_stream,
    strict_reply,
)
from test_streaming import QUESTION, chunks, rebuilt, streamer

UKRAINIAN = Question(text="Скільки днів щорічної відпустки?")


def with_language(stream: list[bytes], language: str) -> list[bytes]:
    """The same stream, its `metadata` naming `language` as the writer does."""
    head, rest = stream[0], stream[1:]
    assert head == AnswerEventWriter(REQUEST_ID).metadata()
    return [AnswerEventWriter(REQUEST_ID).metadata(language=Language(language)), *rest]


# --- The field, on the native stream --------------------------------------------------


@pytest.mark.parametrize(
    ("question", "language"),
    [(QUESTION, "en"), (UKRAINIAN, "uk")],
    ids=["english", "ukrainian"],
)
async def test_the_server_names_the_language_of_the_question(
    question: Question, language: str
) -> None:
    sent = await chunks(streamer(Recording()), question)

    (_, metadata) = blocks(sent)[0]
    assert metadata["language"] == language
    assert list(metadata) == ["version", "request_id", "language"]
    assert rebuilt(sent).language is Language(language)


def test_the_field_keeps_version_2() -> None:
    (_, metadata) = blocks(with_language(answer_stream(), "uk"))[0]

    assert metadata["version"] == "2"


def test_a_stream_without_the_field_still_reads_and_names_no_language() -> None:
    old = answer_stream()
    new = with_language(old, "en")

    before, after = read(*old), read(*new)

    assert before.language is None
    assert after.language is Language.ENGLISH
    assert (before.outcome, before.text, before.citations, before.usage) == (
        after.outcome,
        after.text,
        after.citations,
        after.usage,
    )


def metadata_block(data: str) -> bytes:
    return f"id: 0\nevent: metadata\ndata: {data}\n\n".encode()


ID = f'"request_id":"{REQUEST_ID}"'


@pytest.mark.parametrize(
    "data",
    [
        f'{{"version":"2",{ID},"language":null}}',
        f'{{"version":"2",{ID},"language":"mixed"}}',
        f'{{"version":"2",{ID},"language":"unknown"}}',
        f'{{"version":"2",{ID},"language":"EN"}}',
        f'{{"version":"2",{ID},"language":""}}',
        f'{{"version":"2",{ID},"language":1}}',
        f'{{"version":"2","language":"en",{ID}}}',
        f'{{"version":"2",{ID},"language":"en","language":"uk"}}',
        f'{{"version":"2",{ID},"language":"\\u0065n"}}',
        f'{{"version":"1",{ID},"language":"en"}}',
    ],
    ids=[
        "null",
        "mixed",
        "unknown",
        "upper-case",
        "empty",
        "number",
        "other-order",
        "twice",
        "escaped",
        "version-1",
    ],
)
def test_a_language_the_server_never_writes_is_refused(data: str) -> None:
    rest = answer_stream()[1:]

    assert refused(metadata_block(data), *rest) is StreamDefect.MALFORMED


@pytest.mark.parametrize(
    "language",
    [Language.MIXED, Language.UNKNOWN, "en", "uk", object()],
    ids=["mixed", "unknown", "str-en", "str-uk", "object"],
)
def test_the_writer_refuses_a_language_it_cannot_name(language: Any) -> None:
    writer = AnswerEventWriter(REQUEST_ID)

    with pytest.raises(InvalidEventStream) as caught:
        writer.metadata(language=language)

    assert caught.value.defect is StreamDefect.MALFORMED
    # A refused event changes nothing: the first event is still metadata.
    assert writer.metadata(language=Language.UKRAINIAN).startswith(b"id: 0\n")


@settings(max_examples=60, deadline=None)
@given(
    language=st.sampled_from(["en", "uk"]),
    cuts=st.lists(st.integers(min_value=0, max_value=4000), max_size=8),
)
def test_the_field_reads_the_same_however_the_bytes_are_split(
    language: str, cuts: list[int]
) -> None:
    whole = b"".join(with_language(answer_stream(), language))
    points = sorted({min(cut, len(whole)) for cut in cuts})
    pieces = [
        whole[a:b] for a, b in zip([0, *points], [*points, len(whole)], strict=True)
    ]

    assert read(*pieces).language is Language(language)


# --- The OpenAI adapter, unchanged ----------------------------------------------------


@pytest.mark.parametrize("language", ["en", "uk"])
async def test_the_streamed_chunks_are_the_same_bytes_with_or_without_the_field(
    language: str,
) -> None:
    old = answer_stream()
    new = with_language(old, language)

    async def translated(native: list[bytes]) -> bytes:
        stream = chunk_stream(NativeEvents(native), include_usage=True)
        try:
            return b"".join([chunk async for chunk in stream])
        finally:
            await stream.aclose()

    assert await translated(new) == await translated(old)


@pytest.mark.parametrize("language", ["en", "uk"])
def test_the_completion_is_the_same_with_or_without_the_field(language: str) -> None:
    old = read(*answer_stream())
    new = read(*with_language(answer_stream(), language))

    def completion(answer: Any) -> str:
        return chat_completion(
            answer, model=CompatibleModel(), created=CREATED, language=Language.ENGLISH
        ).model_dump_json()

    assert completion(new) == completion(old)


# --- Both transports, one workflow ----------------------------------------------------


class Opened(AnswerStreamer):
    """The real native workflow, keeping what each `open` was asked."""

    def __init__(self, model: Recording) -> None:
        # The parts `test_streaming.streamer` wires, taken over as they are.
        self.__dict__.update(streamer(model).__dict__)
        self.calls: list[tuple[str, AuthorizationContext, UUID]] = []

    async def open(
        self, question: Question, *, reader: AuthorizationContext, request_id: UUID
    ) -> AnswerStream:
        self.calls.append((question.text, reader, request_id))
        return await super().open(question, reader=reader, request_id=request_id)


def app_over(answering: Opened) -> Any:
    return create_app(
        streamer=answering, authenticator=Authenticator(Verifier(TOKENS), POLICY)
    )


async def native(app: Any, text: str, request_id: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as http:
        return await http.post(
            "/v1/questions",
            json={"text": text},
            headers={"Authorization": "Bearer user-token", "X-Request-ID": request_id},
        )


IDS = [f"00000000-0000-0000-0000-0000000001{n:02x}" for n in range(3)]


async def test_every_transport_opens_the_one_workflow_once() -> None:
    answering = Opened(Recording())
    app = app_over(answering)

    on_native = await native(app, QUESTION.text, IDS[0])
    on_chat = await post(app, ASK, headers={"X-Request-ID": IDS[1]})
    on_stream = await post(
        app, {**ASK, "stream": True}, headers={"X-Request-ID": IDS[2]}
    )

    assert [r.status_code for r in (on_native, on_chat, on_stream)] == [200] * 3
    assert [(text, UUID(str(rid))) for text, _, rid in answering.calls] == [
        (QUESTION.text, UUID(request_id)) for request_id in IDS
    ]
    # One verified User, the same reader on every transport.
    assert len({reader for _, reader, _ in answering.calls}) == 1


async def test_both_transports_answer_with_the_one_answer() -> None:
    app = app_over(Opened(Recording()))

    on_native = rebuilt([(await native(app, QUESTION.text, IDS[0])).content])
    on_chat = (await post(app, ASK)).json()["choices"][0]["message"]["content"]

    assert on_native.outcome is StreamOutcome.ANSWERED
    assert on_chat.startswith(on_native.text + "\n\n**Sources**")


async def test_the_native_language_matches_the_adapters_sources_heading() -> None:
    app = app_over(Opened(Recording()))
    asked = {**ASK, "messages": [{"role": "user", "content": UKRAINIAN.text}]}

    on_native = rebuilt([(await native(app, UKRAINIAN.text, IDS[0])).content])
    on_stream = strict_reply((await post(app, {**asked, "stream": True})).content)

    assert on_native.language is Language.UKRAINIAN
    assert "**Джерела**" in on_stream.content


async def test_the_field_never_reaches_an_openai_client() -> None:
    app = app_over(Opened(Recording()))

    on_chat = await post(app, ASK)
    on_stream = await post(app, {**ASK, "stream": True})

    for raw in (on_chat.content, on_stream.content):
        assert b"language" not in raw
    assert "content-language" not in on_chat.headers
    assert "content-language" not in on_stream.headers


# --- Diagnose a broken stream ---------------------------------------------------------


def records(caplog: pytest.LogCaptureFixture, message: str) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.getMessage().startswith(message)]


async def test_a_metadata_event_the_reader_refuses_is_a_failed_chat_stream(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    broken = [
        metadata_block(f'{{"version":"2",{ID},"language":"mixed"}}'),
        *answer_stream()[1:],
    ]

    stream = chunk_stream(NativeEvents(broken))
    try:
        sent = [chunk async for chunk in stream]
    finally:
        await stream.aclose()

    # Not even the role chunk: one error event, and no [DONE].
    (only,) = sent
    assert only.startswith(b"data: ")
    assert only.endswith(b"\n\n")
    error = json.loads(only.removeprefix(b"data: "))["error"]
    assert error["code"] == "internal_error"
    (unusable,) = records(caplog, "native answer stream unusable")
    assert unusable.getMessage().endswith("InvalidEventStream")
    (ended,) = records(caplog, "chat stream ended")
    assert ended.chat_stream == {  # type: ignore[attr-defined]
        "completion_id": completion_id(REQUEST_ID),
        "outcome": "failed",
    }


def test_the_reader_names_the_defect_and_never_the_value() -> None:
    reader = AnswerEventReader()

    with pytest.raises(InvalidEventStream) as caught:
        reader.feed(metadata_block(f'{{"version":"2",{ID},"language":"SECRET"}}'))

    assert caught.value.defect is StreamDefect.MALFORMED
    assert "SECRET" not in str(caught.value)
    assert caught.value.__cause__ is None


@pytest.mark.parametrize("stream", [False, True], ids=["native", "chat-stream"])
async def test_a_first_event_the_writer_refuses_is_an_http_error_recorded_as_failed(
    stream: bool, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    def refuse(self: AnswerEventWriter, *, language: Language | None = None) -> bytes:
        raise InvalidEventStream(StreamDefect.MALFORMED)

    monkeypatch.setattr(AnswerEventWriter, "metadata", refuse)
    app = app_over(Opened(Recording()))

    if stream:
        response = await post(app, {**ASK, "stream": True})
        code = response.json()["error"]["code"]
    else:
        response = await native(app, QUESTION.text, IDS[0])
        code = response.json()["code"]

    # Nothing was sent yet, so it is a plain HTTP error, not a cut stream.
    assert (response.status_code, code) == (500, "internal_error")
    (ended,) = records(caplog, "answer stream ended")
    record = ended.answer_stream  # type: ignore[attr-defined]
    assert (record["outcome"], record["failure"]) == ("failed", "InvalidEventStream")
