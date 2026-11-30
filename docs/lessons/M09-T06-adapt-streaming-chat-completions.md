# M09-T06 — Adapt streaming chat completions

Task: [M09-T06 — Adapt streaming chat completions](../curriculum/milestones/M09-product-interfaces/M09-T06-adapt-streaming-chat-completions.md)

Ukrainian version: [M09-T06-adapt-streaming-chat-completions.uk.md](M09-T06-adapt-streaming-chat-completions.uk.md)

## What you will do

This lesson lets an OpenAI client ask for its answer as a stream. In M09-T05 the adapter answered `POST /openai/v1/chat/completions` with one JSON body, and refused `stream: true`. Open WebUI asks for a stream by default, so it could not use the adapter yet. Now the adapter accepts `stream: true` and answers in OpenAI's streaming format, built from the same native event stream that `POST /v1/questions` sends.

This lesson includes coding. Steps 2 to 7 write code and tests; Steps 1, 8, 9, and 10 do not.

A concrete example. The client sends the T05 request with two more fields:

```text
POST /openai/v1/chat/completions
Authorization: Bearer eyJhbGciOi...
{"model": "knowledge-base", "stream": true, "stream_options": {"include_usage": true},
 "messages": [{"role": "user", "content": "How many days of annual leave do I get?"}]}

-> 200 Content-Type: text/event-stream

data: {"id":"chatcmpl-6f1c...","object":"chat.completion.chunk","created":1795740000,"model":"knowledge-base","choices":[{"index":0,"delta":{"role":"assistant","content":""},"finish_reason":null}],"usage":null}

data: {"id":"chatcmpl-6f1c...",...,"choices":[{"index":0,"delta":{"content":"Every employee receives 24 days of leave."},"finish_reason":null}],"usage":null}

data: {"id":"chatcmpl-6f1c...",...,"choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":null}

data: {"id":"chatcmpl-6f1c...",...,"choices":[],"usage":{"prompt_tokens":300,"completion_tokens":30,"total_tokens":330}}

data: [DONE]
```

The first chunk arrives as soon as the native stream starts. The text arrives only once the native workflow has decided to answer. Block 1 explains why.

| What the task asks | Where it is done |
|---|---|
| Map native SSE events into compatible chunks | Block 1; Step 4 |
| Correct framing | Block 1; Steps 4 and 7 (`strict_reply`) |
| Finish reasons | Block 1; Step 4 |
| Usage policy | Block 3; Steps 2 and 4 |
| Errors | Block 2; Steps 4 and 5 |
| Cancellation | Block 4; Steps 4, 5, and 7 |
| A strict test client reconstructs the same Answer as the native stream | Step 7 |
| Replay or cancellation behaviour is explicit | Blocks 2 and 4; Step 10 |
| Explain what would falsify the design | Step 8 and the reflection questions |

Terms this lesson needs:

- **Server-Sent Events (SSE):** a way to send many small messages over one HTTP response. Each message is a few text lines ending with a blank line. The native stream uses `id:`, `event:`, and `data:` lines; OpenAI's uses only `data:` lines.
- **Chunk:** one OpenAI streaming message, a `chat.completion.chunk` object. It carries a **delta**: the piece to add to what the client already shows, such as `{"content": "Every employee"}`.
- **Finish reason:** the field that says the answer is over and why. This service always says `stop`, meaning "the answer ended normally".
- **`[DONE]`:** the last message of a complete OpenAI stream, `data: [DONE]`. A stream that ends without it was cut off.
- **Headers sent:** the moment the HTTP status line and headers leave the server. After that the status, here 200, cannot change any more.
- **Held text:** Answer text the adapter has read from the native stream but not yet sent, because the native workflow has not yet decided whether to keep it.

## Before you begin

This section explains each decision the lesson's code depends on. Each block shows a real situation in this project, what would go wrong without the decision, the fact underneath it, and the fix. Read it first: the steps rely on it.

### 1. The text is held until the native stream decides

The native stream sends the model's text as it arrives, and decides at the end whether the client may keep it. An OpenAI client cannot take text back, so the adapter must wait for that decision before it sends any text.

**The situation.** A user asks "How many days of annual leave do I get?". The search finds the leave policy. The model writes "You get 99 days and a car." The support check then finds that no Evidence supports this sentence, and the policy abstains with the reason `unsupported`. This is the case `test_an_unsupported_answer_is_withdrawn_and_sends_no_citation` already covers for the native stream.

**What happens, moment by moment**, if the adapter sent each native `text_delta` on as an OpenAI chunk:

| Moment | Native server sends | Native client shows | OpenAI client would show |
|---|---|---|---|
| 1 | `metadata` | nothing yet | nothing yet |
| 2 | `text_delta` "You get 99 d" | "You get 99 d" | "You get 99 d" |
| 3 | `text_delta` "ays and a car." | "You get 99 days and a car." | "You get 99 days and a car." |
| 4 | `checking` | the same | the same |
| 5 | `usage`, then `completion` with `abstain`, `unsupported` | **only** the fixed message: "I could not verify an answer against the documents." | "You get 99 days and a car." followed by the fixed message |

**The hidden fact.** The two protocols disagree about what streamed text means. In the native protocol, text is a draft: a `completion` that abstains, or an `error`, **replaces** it with a fixed message (see `StreamedAnswer` in `answering/events.py`). In OpenAI's protocol, every delta is final: the client only **appends**, and no message can remove text it already shows. Open WebUI also saves what it shows into the chat history.

**How bad it is.** Without holding, the user reads a claim the policy rejected, the same claim stays in their chat history, and the abstention message looks like an odd footnote. This breaks the whole point of the abstention policy (M06). It also breaks the task's acceptance rule: a strict client would rebuild a different Answer from the native client.

**The fix.** The adapter reads native events but sends no text until the terminal event (`completion` or `error`). Then it sends what a native client keeps, in one content chunk:

```python
# Was (the obvious translation): text goes on as it comes
if event.name is EventName.TEXT_DELTA:
    yield chunk({"content": event.data.text})

# Became: read everything, send only what the native client keeps
answer = reader.close()          # the native client's final view
yield chunk({"content": reply_content(answer)})   # text, or the fixed message
```

| What changes for the OpenAI client | What stays the same |
|---|---|
| No text appears while the model writes | The first chunk (the role) still arrives at once |
| The whole text arrives in one chunk at the end | The final text equals the native client's |
| A rejected draft is never shown | Abstentions show the same fixed message as natively |

The cost is real: the user does not see the answer "being typed". Over the native API they still do. The native deadline is 30 seconds (`timeout_seconds` in `openai_answering.py`), so the wait is bounded.

**Analogy.** A live TV interview with a seven-second delay: the producer hears everything first and can cut a sentence before it goes out. The native client is the producer; the OpenAI client is the audience, who only ever sees what was cleared.

### 2. Before the headers and after the headers: two kinds of failure

A failure can happen before the adapter has started its response or after. Before, it is still a normal HTTP error. After, the status 200 is already out, so the failure must travel inside the stream.

**The situation.** Two failures through a streaming request:

| Failure | When it happens | Status already sent? | What the client gets |
|---|---|---|---|
| The search is down (`ConnectionError`) | inside `AnswerStreamer.open`, before any byte | no | HTTP 503 in OpenAI's error shape, as in T05 |
| The model is rate-limited (`ChatModelRateLimited`) half-way | inside the native stream, after `metadata` | yes, 200 | one event `data: {"error": {...}}`, and no `[DONE]` |

**The hidden fact.** An HTTP response starts with its status line, and the server sends it before the first byte of the body. `EventStreamResponse` sends `200` as soon as it starts iterating. From then on, the only way to report a failure is in the body. OpenAI's Python client checks each `data:` line: when the JSON has an `error` key, it raises `openai.APIError` with that error's `code`.

**How bad it would be otherwise.** If the adapter sent `[DONE]` after an error, a client that ignores `error` objects would think the stream finished normally with empty text. If it sent nothing at all, the client would see a stream that just stops. Without `[DONE]` and with an error event, every client can tell the stream failed.

**The fix.** The native error code becomes OpenAI's error body, with the same code and message as T05's HTTP error:

```python
# Was (T05, non-stream): the whole native stream is read first, so a late failure is still HTTP
if answer.outcome is StreamOutcome.FAILED:
    return compatible_refusal(answer_failure_refusal(answer), request)

# Became (stream): the status is out, so the failure is the last event, with no [DONE]
if answer is None or answer.outcome is StreamOutcome.FAILED:
    yield _data(self._failed(answer))
```

Text held before the error is never sent, so the client never sees half an answer. A broken native stream (one that ends without a terminal event, or breaks its rules) is reported as `internal_error`.

### 3. Usage only when asked for

OpenAI sends token usage in a stream only when the request says `"stream_options": {"include_usage": true}`. Then one extra chunk, with an empty `choices` list and the `usage` object, comes just before `[DONE]`. Every other chunk carries `"usage": null`.

The adapter follows the same rule. `stream_options` may hold only `include_usage`; any other option is `unsupported_parameter`. As OpenAI does, `stream_options` without `stream: true` is a 400 (`invalid_request`, param `stream_options`). An abstention where no model was asked reports zeros, as T05's completion does.

### 4. Cancellation, and the adapter's own record (review finding)

When a client leaves, the native stream must be closed so the model stops. The adversarial review found that the native record can then say `completed` even though the client got no text. The adapter now keeps its own record of whether the client really received the end.

**Closing.** `EventStreamResponse` already watches for the client leaving and then calls `aclose()` on the body it streams. The adapter's `ChatChunkStream.aclose()` closes its own chunks and then the native `AnswerStream`. That closes the model's stream, and the native record ends `cancelled`. If the client leaves before the native stream opens, the route answers 499, as in T05.

**The situation the review found.** A slow client asks for a stream and the answer is ready:

| Moment | Adapter | Native stream | Client |
|---|---|---|---|
| 1 | sends the role chunk | sent `metadata` | has the role chunk |
| 2 | reads text, holds it | sends `text_delta`s, `citation`, `usage` | nothing new |
| 3 | reads `completion` | sets its record to `completed`, waits at `yield completion` | nothing new |
| 4 | writes the content chunk; the write hangs | waits | is slow, then leaves |
| 5 | is closed by `EventStreamResponse` | is closed; its record says **`completed`, `answered`, text `kept`** | got only the role chunk |

**The hidden fact.** An async generator stops at each `yield` until its consumer asks for the next item. So code placed just **after** a `yield` runs only once the consumer has taken that item and come back. The native stream sets `completed` **before** `yield completion`, on purpose: the native test `test_a_client_that_read_the_terminal_event_and_left_is_not_cancelled` (in `tests/test_stream_failures.py`) says that a reader who took the terminal event got the whole stream. For a native client, that reader is the client. Through the adapter, that reader is the adapter, and the text still has to be written.

**How bad it is.** The user's answer and the audit event are fine: the audit records the decision, by design, before the Citations are sent. Only the operator's log is wrong: it says the user got the answer when they did not. That matters when someone investigates "I never got an answer".

**The fix.** The native contract stays as it is, because an earlier lesson pinned it with a test. Instead, the adapter logs its own record, "chat stream ended", and sets the outcome only **after** its last `yield`:

```python
# Was: no record of what the client received
yield DONE

# Became: set after the yield, so it runs only once [DONE] was taken
yield DONE
outcome = "completed"
# ... and in `finally`: self._end(outcome)   -> "completed", "failed", or "cancelled"
```

| Event | Native record | Adapter record |
|---|---|---|
| Client reads everything up to `[DONE]` | `completed` | `completed` |
| Client leaves while the held text is written | `completed` | `cancelled` |
| Model fails, error event written | `failed` | `failed` |
| Client leaves while the model writes | `cancelled` | `cancelled` |

**Analogy.** A courier's tracking page says "out for delivery" when the parcel leaves the depot. That is true for the depot, but only the doorstep scan says the customer got it. The adapter's record is the doorstep scan.

### Other review findings

- **Text that looks like framing.** An answer containing a line break, `data: [DONE]`, `\r\n`, or U+2028 could, in theory, end an event early or fake `[DONE]`. It cannot: the chunk is JSON, and JSON writes every line break as the two characters `\n`. A Hypothesis test and a fixed hostile text check this.
- **Closing from another task.** Calling `aclose()` while another task is inside `anext()` raises `RuntimeError: aclose(): asynchronous generator is already running`. `EventStreamResponse` only closes after its writing task has finished, so this cannot happen in the app. Do not share one `ChatChunkStream` between tasks.

### Known limits

- No bytes are sent while the text is held. A proxy that cuts idle connections sooner than the 30-second native deadline could cut the stream. nginx's default is 60 seconds. SSE comments (`: keep-alive`) on each held `text_delta` would fix this; they are not added here.
- The answer does not appear "as it is typed" through the adapter. The native API still streams text live.
- Citations are not part of the chunks yet. M09-T07 adds them.
- A follow-up is still answered as a standalone Question, as in T05.
- No production entry point builds the app yet, so the route runs only in tests until a composition root wires `AnswerStreamer`.

## Step 1 — Read, predict, and see the check fail

No coding in this step.

This step makes you commit to predictions before the code exists, so the results later mean something. Read:

- `src/knowledge_service/answering/events.py`: the module docstring, `AnswerEventReader.feed` and `close`, and `StreamedAnswer`.
- `src/knowledge_service/app.py`: `EventStreamResponse` and the `create_chat_completion` route.
- `src/knowledge_service/answering/streaming.py`: `AnswerStream`, and the lines around `yield completion`.

Write three predictions in your work log:

1. What the T05 route answers today for `"stream": true`: status, `code`, and `param`.
2. In the native stream for "You get 99 days and a car.", which events carry the text, and which event tells the client to throw it away.
3. When `EventStreamResponse` closes the body it streams, which method does it call, and what must that method close for the model to stop?

Then run:

```bash
uv run pytest tests/test_compatible_chat_stream.py -q
```

Check: pytest prints `ERROR: file or directory not found: tests/test_compatible_chat_stream.py` and `no tests ran`, with exit code 4. Write the result in your log.

## Step 2 — Accept `stream` and `stream_options` in the chat translation

Coding step.

**In plain words.** The request check learns to accept a stream request and its one option, whether to send usage at the end. It also shares three small pieces of the T05 answer-building code, so the streaming code can reuse them: the completion's ID, the text the client shows, and the token counts. Afterwards the non-stream path works exactly as before, and the stream path has everything it needs from this file.

| Change | What it does |
|---|---|
| `StreamOptions` | Accepts only `include_usage`, strictly typed; any other option is `unsupported_parameter` |
| `ChatRequest.stream_options` | The new field |
| `question_of` | No longer refuses `stream: true`; refuses `stream_options` without `stream: true` |
| `completion_id`, `reply_content`, `chat_usage` | Pulled out of `chat_completion`, so both paths build the same values |

In `src/knowledge_service/compatibility/chat.py`, update the first bullet of the module docstring:

```python
- **Only what it can honour.** A request names the configured model and
  sends `messages`, and at most `stream`, `stream_options` with
  `include_usage`, and `n: 1` besides. Any other parameter, such as
  `temperature`, `max_tokens`, or `tools`, is refused with
  `unsupported_parameter` and its name, never ignored: the native
  workflow has fixed generation settings and a fixed answer format.
```

Add the import, next to the `typing` import:

```python
from uuid import UUID
```

Add `StreamOptions` above `ChatRequest`, and the new field to `ChatRequest`:

```python
class StreamOptions(BaseModel):
    """How to stream: only whether the usage comes as a last chunk."""

    model_config = ConfigDict(extra="forbid", strict=True)

    include_usage: bool | None = None


class ChatRequest(BaseModel):
    """The parameters of `POST /chat/completions` this adapter reads."""

    model_config = ConfigDict(extra="forbid", strict=True)

    model: str
    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_CHAT_MESSAGES)
    stream: bool | None = None
    stream_options: StreamOptions | None = None
    n: int | None = None
```

In `question_of`, replace the `if request.stream:` block (the one that refused streaming) with:

```python
    if request.stream_options is not None and not request.stream:
        # As OpenAI answers it: the options of a stream need a stream.
        raise ChatRefusal(
            400,
            "invalid_request",
            "Stream options are only allowed when streaming",
            "stream_options",
        )
```

Replace the body of `chat_completion` after its docstring, and add the three helpers below it:

```python
    return ChatCompletion(
        id=completion_id(answer.request_id),
        created=created,
        model=model.model_id,
        choices=[ChatChoice(message=AssistantMessage(content=reply_content(answer)))],
        usage=chat_usage(answer),
    )


def completion_id(request_id: UUID) -> str:
    """The completion's ID: the request's, so logs and replies match."""
    return f"chatcmpl-{request_id.hex}"


def reply_content(answer: StreamedAnswer) -> str:
    """What the client shows: the Answer's text, or the abstention's message."""
    if answer.outcome is StreamOutcome.ANSWERED:
        return answer.text
    if answer.outcome is StreamOutcome.ABSTAINED and answer.message is not None:
        return answer.message
    raise ValueError("only an answered or abstained Answer has a completion")


def chat_usage(answer: StreamedAnswer) -> ChatUsage:
    """The tokens billed for the Answer; zero when no model was asked."""
    usage = answer.usage
    return ChatUsage(
        prompt_tokens=0 if usage is None else usage.input_tokens,
        completion_tokens=0 if usage is None else usage.output_tokens,
        total_tokens=0 if usage is None else usage.total_tokens,
    )
```

`strict=True` matters here: without it, Pydantic would turn `"include_usage": "yes"` into `True`. With it, a wrong type is a 400.

Check: `uv run pytest tests/test_compatible_chat.py -q` gives `2 failed, 62 passed`. The two failures are the T05 cases that expect `stream: true` and `stream_options` to be refused; Step 6 removes them.

## Step 3 — Let OpenAI's error body be built without a response

Coding step.

**In plain words.** Today the adapter can only build an OpenAI error as a whole HTTP response. A stream error is not a response, it is one event inside the stream, so the error body must be buildable on its own. This step splits the body out, and the existing function keeps working by calling it.

In `src/knowledge_service/compatibility/models.py`, replace `compatible_error` with these two functions:

```python
def compatible_error_body(
    *, status_code: int, code: str, message: str, param: str | None = None
) -> CompatibleError:
    """OpenAI's error body for a status, with the native code and message."""
    return CompatibleError(
        error=CompatibleErrorDetail(
            message=message,
            type=_ERROR_TYPES.get(status_code, "server_error"),
            param=param,
            code=code,
        )
    )


def compatible_error(
    *,
    status_code: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
    param: str | None = None,
) -> JSONResponse:
    """An error response in OpenAI's shape, with the native code and message."""
    body = compatible_error_body(
        status_code=status_code, code=code, message=message, param=param
    )
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(mode="json"),
        headers=headers,
    )
```

The status code still picks the error `type`: a 429 is `rate_limit_error` in both the HTTP error and the stream event.

Check: `uv run pytest tests/test_compatible_models.py -q` passes as before.

## Step 4 — Write the stream translation

Coding step.

**In plain words.** This new file is the streaming adapter itself. It reads the native events one by one. It sends the role chunk as soon as the native stream starts, and keeps everything else back until the native stream says how it ends. Then it sends what a native client would keep, the end marker, and the usage if asked. A failure becomes an error event instead. Closing it closes the native stream, and it logs whether the client really got the end.

| Part | What it holds or does |
|---|---|
| `ChunkChoice`, `ChatCompletionChunk` | OpenAI's chunk shape; `delta` is a plain dict, so the role chunk, content chunk, and finish chunk each hold only their own keys |
| `ChatChunkStream.__init__` | Keeps the native stream and the values every chunk repeats; builds the generator but does not start it |
| `headers_sent` | Passes the call on, so the native record knows the headers went out (`EventStreamResponse` calls it) |
| `aclose` | Closes the chunks, then the native stream, then makes sure a record exists |
| `_translated` | The translation: role chunk at `metadata`, hold, then content, finish, usage, `[DONE]`; or one error event |
| `_end` | Logs "chat stream ended" once, with the completion ID and outcome, never text |
| `_data` | One SSE event: `data: <JSON>` and a blank line |

Three details are easy to miss:

- `reader.feed` returns only the events completed by a block, and `reader.close()` checks the stream ended properly. A native stream with no terminal event fails there, and becomes `internal_error`.
- `except Exception` does not catch `GeneratorExit` or `CancelledError`, which are `BaseException`s. So a client that leaves is never turned into an error event.
- `outcome = "completed"` stands **after** `yield DONE`, for the reason in Block 4. Moving it one line up makes a test fail (Step 8).

Create `src/knowledge_service/compatibility/chat_stream.py`:

```python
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
        failed: Callable[[StreamedAnswer | None], CompatibleError],
    ) -> None:
        self._events = events
        self._id = completion_id
        self._model = model.model_id
        self._created = created
        self._include_usage = include_usage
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
            yield self._chunk({"content": reply_content(answer)})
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
```

Check: `uv run pyright src/knowledge_service/compatibility` reports `0 errors`.

## Step 5 — Route `stream: true` to the translation

Coding step.

**In plain words.** The chat route now looks at `stream`. Without it, nothing changes. With it, the route opens the native stream exactly as the native question route does, so failures before the first byte are still HTTP errors and a client that leaves early gets 499. Then it hands the native stream to the new translation and returns it as an SSE response.

In `src/knowledge_service/app.py`, extend the two compatibility imports:

```python
from knowledge_service.compatibility.chat import (
    MAX_CHAT_BODY_BYTES,
    ChatCompletion,
    ChatRefusal,
    chat_completion,
    chat_request,
    completion_id,
    question_of,
)
from knowledge_service.compatibility.chat_stream import ChatChunkStream
from knowledge_service.compatibility.models import (
    CompatibleError,
    CompatibleModel,
    ModelList,
    compatible_error,
    compatible_error_body,
    model_list,
)
```

After `answer_failure_refusal`, add the function that turns a failed stream into OpenAI's error body. It reuses T05's mapping, so the code and message match the non-stream error:

```python
def chat_stream_error(answer: StreamedAnswer | None) -> CompatibleError:
    """The `error` event that ends a chat stream; None is a broken stream."""
    refusal = (
        failure_refusal(FailureKind.INTERNAL)
        if answer is None
        else answer_failure_refusal(answer)
    )
    return compatible_error_body(
        status_code=refusal.status_code, code=refusal.code, message=refusal.message
    )
```

Before `request_id_from`, add the shared SSE headers, so both stream routes send the same ones:

```python
def event_stream_headers(request_id: UUID) -> dict[str, str]:
    """No cache and no proxy buffering, so each event leaves at once."""
    return {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "X-Request-ID": str(request_id),
    }
```

In `create_chat_completion`, keep the parsed request, because the route now needs `stream` and `stream_options`:

```python
            body = await read_bytes(request, MAX_CHAT_BODY_BYTES)
            chat = chat_request(body)
            question = question_of(chat, offered_model)
```

Right after `answering = streamer` and before `async def answered()`, add the stream branch:

```python
        if chat.stream:
            try:
                events = await _unless_client_leaves(
                    request,
                    answering.open(
                        question, reader=caller.reader, request_id=request_id
                    ),
                    AnswerStream.aclose,
                )
            except asyncio.CancelledError:
                raise
            except Exception as error:
                # Nothing was sent yet, so a failure is still a plain HTTP error.
                logger.error("chat completion failed: %s", type(error).__name__)
                return compatible_refusal(
                    failure_refusal(classify_failure(error)), request
                )
            if events is None:
                # Nobody is left to read it; 499 marks the request in access logs.
                return Response(status_code=499)
            options = chat.stream_options
            chunks = ChatChunkStream(
                events,
                completion_id=completion_id(request_id),
                model=offered_model,
                created=int(time.time()),
                include_usage=options is not None and options.include_usage is True,
                failed=chat_stream_error,
            )
            return EventStreamResponse(chunks, headers=event_stream_headers(request_id))
```

`AnswerStream.aclose` is passed as `discard`: if the native stream opens just as the client leaves, `_unless_client_leaves` closes it, so its record still ends. `include_usage is True` treats `null` and `false` the same.

Finally, at the end of `ask_question`, use the shared headers:

```python
        return EventStreamResponse(events, headers=event_stream_headers(request_id))
```

Check: `uv run pyright src` reports `0 errors`.

## Step 6 — Update the T05 refusal tests

Coding step.

**In plain words.** Two T05 test cases say that `stream: true` and `stream_options` are refused. That is no longer true, so they go. Their new behaviour is tested in Step 7.

In `tests/test_compatible_chat.py`, in the parameter list of `test_a_parameter_it_cannot_honour_is_refused_by_name`, delete these two lines:

```python
        ({"stream_options": {"include_usage": True}}, "stream_options"),
        ({"stream": True}, "stream"),
```

Check: `uv run pytest tests/test_compatible_chat.py -q` gives `62 passed`.

## Step 7 — Write the strict client and the stream tests

Coding step.

**In plain words.** These tests read the stream the way a picky client would and compare the result with what a native client gets from the same native stream. The first group feeds hand-written native streams straight into the translation, including random text and hostile text. The second group goes through the real route with the real native workflow and OpenAI's own client. The last group checks the adapter's record of delivery.

| Helper or group | What it does |
|---|---|
| `strict_reply` | Accepts only the documented framing: one `data:` line per event, the same ID, time, and model in every chunk, the role chunk first, content only in content chunks, one `stop`, the usage chunk last, then `[DONE]`, or an error and no `[DONE]`. Returns the rebuilt text, finish reason, usage, and error |
| `NativeEvents`, `translated`, `native` | A native stream of fixed blocks (written by the real `AnswerEventWriter`), the adapter's bytes for it, and the native client's view of it |
| Hypothesis tests | Any text is rebuilt exactly; a `MARKER` streamed before an abstention never appears in the bytes |
| Route tests | OpenAI's client streams the Answer; a withdrawn Answer sends only the message; a mid-stream failure is an error event that the SDK raises; option checks; a client that leaves mid-answer closes the model; 499 before the stream |
| Record tests | "chat stream ended" says `completed`, `failed`, or `cancelled`, including the slow client of Block 4 |

The tests reuse fakes from earlier lessons: `answer_stream`, `CITATIONS`, `UNSUPPORTED` from `test_answer_events.py`; `app_with`, `post`, `sdk`, `raw_scope` from `test_compatible_chat.py`; `streamer`, `reply_json`, `READER` from `test_streaming.py`.

Create `tests/test_compatible_chat_stream.py`:

```python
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

    assert reply.content == native(blocks).text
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

    assert reply.content == native(blocks).text == "".join(deltas)


async def test_text_that_looks_like_framing_stays_inside_its_chunk() -> None:
    text = 'Ends here.\n\ndata: [DONE]\n\ndata: {"error":{}}\r\n'
    blocks = answer_stream(text)

    raw = await translated(blocks)

    assert strict_reply(raw).content == text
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
    assert reply.content == reply_content(native(blocks))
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
    assert content == ANSWER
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
    assert reply.content == ANSWER


async def test_an_answer_withdrawn_after_its_text_streams_only_the_message() -> None:
    # The model's text streams natively, then the policy finds it unsupported.
    final = reply_json(f"You get 99 days and a car. {MARKER}")
    expected = await native_answer(final=final)

    response = await post(app_with(model=Recording(final=final)), WITH_USAGE)

    assert expected.outcome is StreamOutcome.ABSTAINED
    assert expected.reason is AbstentionReason.UNSUPPORTED
    assert MARKER not in response.text
    reply = strict_reply(response.content)
    assert reply.content == reply_content(expected)
    assert reply.usage is not None
    assert reply.usage["total_tokens"] == USAGE.total_tokens


async def test_a_strict_client_and_a_native_client_rebuild_the_same_answer() -> None:
    expected = await native_answer()

    response = await post(app_with(), WITH_USAGE)

    reply = strict_reply(response.content)
    assert reply.content == reply_content(expected) == ANSWER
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
    assert (reply.content, reply.usage) == (ANSWER, None)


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
```

Check: `uv run pytest tests/test_compatible_chat_stream.py -q` gives `36 passed`.

## Step 8 — Break it on purpose

No coding in this step.

This step proves the tests guard the promises that matter most. Make one change at a time in `src/knowledge_service/compatibility/chat_stream.py`, run, write down the result, and undo the change by hand. Do not use `git checkout` on a file with uncommitted work: it throws that work away.

Run each time with bytecode off, so Python does not reuse an old compiled file:

```bash
PYTHONDONTWRITEBYTECODE=1 uv run pytest -p no:cacheprovider tests/test_compatible_chat.py tests/test_compatible_chat_stream.py tests/test_app_authentication.py -q
```

| Change | Expected |
|---|---|
| Send text live: under the `METADATA` check, add `if event.name is EventName.TEXT_DELTA: yield self._chunk({"content": event.data.text})`, and send the final content only when the outcome is not `ANSWERED` | `5 failed, 397 passed` |
| Add `yield DONE` right after `yield _data(self._failed(answer))` | `4 failed, 398 passed` |
| In `aclose`, replace `await self._events.aclose()` with `pass` | `2 failed, 400 passed` |
| Move `outcome = "completed"` above `yield DONE` | `1 failed, 401 passed` |

After undoing each change: `402 passed`.

What would falsify the design: any byte of text the native client would replace reaching an OpenAI client; a failed stream that ends with `[DONE]`; a stream whose rebuilt text differs from the native client's; a model that keeps generating after the client left; or a "chat stream ended" record that says `completed` when `[DONE]` was not taken.

## Step 9 — Update the architecture and threat model

No coding in this step.

The documents should say what the adapter now accepts and how it streams.

In `docs/architecture.md`, in the paragraph that starts with `` `POST /openai/v1/chat/completions` answers one chat ``, replace its first five lines with:

```markdown
`POST /openai/v1/chat/completions` answers one chat with one native
Question. The same bearer check and `ask_questions` run before the body
is read, and the body is capped at 1 MiB. The request may hold only
`model`, `messages`, `stream`, `stream_options` with `include_usage`,
and `n: 1`; any other parameter,
```

After that paragraph (it ends with "never a 200 with part of an answer."), add a blank line and:

```markdown
With `stream: true`, the same checks run and the native stream is
opened; a failure before that is still an HTTP error. The response is
OpenAI's Server-Sent Events: a role chunk as soon as the native stream
starts, then the Answer's text or the abstention's fixed message, a
chunk with `finish_reason: "stop"`, a usage chunk only when
`stream_options.include_usage` asks for it, and `data: [DONE]`. The
text is held until the native decision, because a native client
replaces streamed text when the stream abstains or fails, and an
OpenAI client can only add to it. A failure after the headers is one
`data: {"error": ...}` event in OpenAI's error shape and no `[DONE]`.
A client that leaves closes the native stream, so the model stops. The
native record says `completed` once the adapter has read the decision,
so the adapter logs "chat stream ended" as well: `completed` only once
`[DONE]` was written, `failed` after an error event, else `cancelled`.
```

In `docs/threat-model.md`, in the entry points table, in the row for `` `POST /openai/v1/chat/completions` ``, replace the start of the last cell, up to "are accepted,", with:

```markdown
Answers the newest user message as one native Question, as one body or, with `stream: true`, as OpenAI's Server-Sent Events that send the text only after the native decision. Needs a bearer token and `ask_questions` before the body is read; the body is capped at 1 MiB. Only `model`, `messages`, `stream`, `stream_options` with `include_usage`, and `n: 1` are accepted,
```

Then replace the next row

```markdown
| Streaming chat completions, citations through the adapter, Open WebUI | Users | M09-T06 to M09-T08 |
```

with:

```markdown
| Citations through the adapter, Open WebUI | Users | M09-T07 to M09-T08 |
```

Check: `make docs-check` exits 0.

## Step 10 — Run the gates and write the evidence

No coding in this step.

Add the new files to git before the hooks run: pre-commit only looks at files git tracks.

```bash
git add -A
uv run ruff format --check .
uv run ruff check .
uv run pyright
make docs-check
make test-unit
make test-integration
git diff --cached --check
uv run pre-commit run
```

On the prototype these gave: 379 files already formatted, all checks passed, 0 errors, docs-check exit 0, and `3849 passed` unit. The integration suite was not run on the prototype. This lesson adds no integration test, so it should pass as before (`952 passed` in M09-T05), with Keycloak and Redis up.

Then write `docs/evidence/M09-T06-streaming-chat-completions.md` in your own words:

- the invariant: an OpenAI client receives exactly what a native client keeps, and never text the native client would replace;
- the owners: `compatibility/chat_stream.py` for framing, holding, and the delivery record; `app.py` for order and failures before the headers; the native workflow for answering, access, audit, and the model's deadline;
- your predictions from Step 1 and what happened;
- the framing: the chunk sequence for an Answer, an abstention, and a failure, with and without `include_usage`;
- cancellation and replay: before the stream, 499; during it, the model is closed and both records say `cancelled`; while the held text is written, the native record says `completed` and the adapter's says `cancelled` (Block 4); a repeated request is a new Question;
- external calls: the adapter makes none of its own; the native 30-second deadline bounds the search and the model;
- the deliberate breaks of Step 8 and the gate results;
- the known limits, and what would falsify the design.

## Completion checklist

- [ ] OpenAI's Python client, with `stream=True`, rebuilds the Answer's text, gets `finish_reason` `stop`, and, with `include_usage`, a last chunk with the billed tokens.
- [ ] A strict client rebuilds the same text as a native client from the same native stream, for an Answer, an abstention, and any text Hypothesis tries.
- [ ] Text the native stream sent before an abstention or an error never appears in the adapter's bytes.
- [ ] A failure before the stream is an HTTP error in OpenAI's shape; a failure after it is one `data: {"error": ...}` event and no `[DONE]`, which OpenAI's client raises as `APIError`.
- [ ] `stream_options` is accepted only with `stream: true` and may hold only `include_usage`.
- [ ] A client that leaves mid-answer closes the model's stream, and the native record ends `cancelled`; a client that leaves before the stream gets 499.
- [ ] "chat stream ended" says `completed` only when `[DONE]` was taken.
- [ ] `tests/test_compatible_chat_stream.py` gives `36 passed`; the four deliberate breaks fail as in Step 8, and the restored code passes.
- [ ] `docs/architecture.md` and `docs/threat-model.md` are updated, and every gate in Step 10 passes, hooks included.
- [ ] The evidence file is written in your own words.

## Reflection questions

1. The model writes "You get 99 days and a car." and the policy then abstains. Walk through what a native client shows at each moment, and what an OpenAI client would show if the adapter sent text as it arrived. Why can the native client recover, and the OpenAI client not?
2. Holding the text means the OpenAI client sees nothing while the model writes. What does the user lose, and what would you need to measure before deciding to send text live after all?
3. The model is rate-limited half-way. Why does the T05 route answer 429, while the streaming route must answer 200 and put the error inside the stream?
4. A client ignores `error` objects. If the adapter ended a failed stream with `[DONE]`, what would that client believe happened?
5. The native record says `completed` while the adapter's says `cancelled`. Which one is right, and for whom? Why did we add a record in the adapter instead of changing the native stream?
6. Which test would fail first if someone later "optimised" the adapter to forward `text_delta` events as they arrive? What does that test plant, and where does it look for it?
