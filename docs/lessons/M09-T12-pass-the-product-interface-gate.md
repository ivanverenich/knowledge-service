# M09-T12 — Pass the product-interface understanding gate

Task: [M09-T12 — Pass the product-interface understanding gate](../curriculum/milestones/M09-product-interfaces/M09-T12-pass-the-product-interface-gate.md)

## What you will do

This lesson closes milestone M09. The service answers Questions through two doors: its own API and an OpenAI-style door that Open WebUI uses. You prove that both doors lead to the same answering code. You redraw how the OpenAI door works, and you break a stream on purpose and read the logs to find out why. Then you add one new field to the native API without changing a single byte an OpenAI client receives.

A concrete example. Alice asks "How long does a VPN session last?" twice: once from a script that calls the native API, once from Open WebUI. Both requests carry her token.

| Moment | Native client (`POST /v1/questions`) | OpenAI client (`POST /openai/v1/chat/completions`) | Inside the service |
|---|---|---|---|
| request arrives | sends `{"text": "..."}` | sends `model`, `messages`, `stream: true` | checks the token, the role, the rate limit, then reads the body |
| the Question is built | the body is the Question | the newest user message becomes the Question | the same `Question` object either way |
| the answer is made | | | `AnswerStreamer.open` runs once: search, checks, the model |
| first event | `metadata` with `"language":"en"`, the new field | a chunk that names the role `assistant` | the native `metadata` event is written |
| text arrives | `text_delta` events, piece by piece | nothing yet: the adapter holds the text | the model streams |
| the decision | `citation`, `usage`, `completion` | one chunk with the whole text and a "Sources" list, then `[DONE]` | the policy decides to answer |

The native client sees the new `language` field. The OpenAI client gets the same bytes it got before this lesson.

| What the task asks | Where it is done |
|---|---|
| Explain native versus compatible interfaces | Blocks 1 and 2; Step 2 |
| Redraw the adapter flow | Step 3 |
| Diagnose a broken stream | Blocks 3 and 6; Steps 5 and 8 |
| Add one native field without breaking compatibility | Blocks 4 and 5; Steps 4, 6, and 7 |
| Evidence proves both transports still invoke one application workflow | Step 6 (`test_every_transport_opens_the_one_workflow_once`) |
| Success, boundary, and typed failure or denial cases; real infrastructure where it matters | Step 6 (unit), Step 10 (the integration suite on PostgreSQL), Step 9 (optional live run) |
| Replay or cancellation behaviour explicit | Block 7 |
| Explain what would falsify the design | Step 8 and the reflection questions |
| Update only affected documentation | Steps 3 and 7 |

This lesson includes coding: Steps 4, 5, 6, and 7 change code and tests. Steps 1, 2, 3, 8, 9, and 10 need no code, although Step 3 edits a document and Step 8 makes a temporary one-line break that you undo.

Terms used in this lesson:

- **Native interface:** the service's own API under `/v1`. Its shapes follow the service's ideas: Question, Evidence, Citation, abstention.
- **Compatible interface, or adapter:** the routes under `/openai/v1`. They speak OpenAI's Chat Completions protocol, so tools built for OpenAI work unchanged. The adapter only translates; it decides nothing.
- **Transport:** the protocol a request arrives in. Here there are two: native SSE and OpenAI's.
- **Workflow:** the code that does the work. Here it is `AnswerStreamer`: search, checks, the model, the decision.
- **SSE (Server-Sent Events):** one HTTP response that stays open and sends text events one after another.
- **Strict reader:** `AnswerEventReader`, which accepts an event only in the exact bytes the writer would send. One extra space or one unknown key, and it refuses the whole stream.
- **Additive change:** a change that only adds, such as a new field. A client that ignores what it does not know keeps working.
- **Minor version:** the middle number of `1.1.0`. It goes up for an additive change. The first number goes up only for a change that breaks a working client.

## Before you begin

This section explains every choice the lesson's code depends on. Read it first; the steps assume it.

### 1. Two doors, one room

The service has one answering workflow, `AnswerStreamer`. Both routes call its `open` method with the same three things: the Question, the reader (who is asking), and the request ID.

```python
# POST /v1/questions, in src/knowledge_service/app.py
streamer.open(question, reader=caller.reader, request_id=request_id)

# POST /openai/v1/chat/completions, the same file
answering.open(question, reader=caller.reader, request_id=request_id)
```

What differs is only the shape of what goes in and what comes out:

| | Native interface | OpenAI-compatible adapter |
|---|---|---|
| Request | `{"text": "..."}` | `model`, `messages`, and a few options; everything else refused by name |
| Who decides what to answer | `AnswerStreamer` | the same `AnswerStreamer` |
| Citations | one `citation` event each, as data | a Markdown "Sources" list at the end of the text |
| Abstention | `completion` with `abstain` and a fixed message | the fixed message as the reply text |
| Failure after the headers | an `error` event | `data: {"error": ...}` and no `[DONE]` |
| Text timing | as the model writes it | all at once, after the decision |

The hidden basic fact: the adapter is a **client** of the native stream. It does not ask the model itself. It opens the native stream, reads it with `AnswerEventReader`, the same strict reader the tests use as a native client, and only then writes OpenAI's chunks. So every rule the native stream keeps, the adapter inherits, and any change to the native stream reaches the adapter through that reader.

Why this matters: authorization, retrieval, the abstention policy, the Citation check, and the audit record live in one place. A second door that called the model directly would need its own copy of each, and the copies would drift apart. ADR 0004 records this choice.

An everyday analogy: a restaurant with a dining room and a delivery window. Both send orders to the same kitchen. The delivery window repacks the food into boxes; it never cooks.

### 2. Why the adapter holds the text back

A native client can take text back. When a stream ends in an abstention, it throws away the streamed text and shows the fixed message instead. An OpenAI client cannot: every chunk it receives is added to the screen.

| Moment | Native stream | What a native client shows | What the adapter sends |
|---|---|---|---|
| model writes "You get 99 days" | `text_delta` "You get 99 days" | "You get 99 days" | the role chunk only |
| the policy finds it unsupported | `completion` with `abstain` | replaces it with the fixed message | one chunk with the fixed message, then `[DONE]` |

If the adapter passed text on as it came, Open WebUI would show the unsupported claim and then the abstention after it. So the adapter waits for the decision. The cost is time: an OpenAI client sees its first words later than a native client.

### 3. A broken stream: what each side sees

"Broken" means the stream breaks its own rules: an event the reader refuses, or a stream that stops without `completion` or `error`. Suppose the native stream's first event has a value the reader does not accept, such as `"language":"mixed"`.

| Moment | Native stream | Adapter | OpenAI client |
|---|---|---|---|
| first event | `metadata` with `"language":"mixed"` | the reader raises `InvalidEventStream` | |
| | | logs `native answer stream unusable: InvalidEventStream` | |
| | | writes one error event | `data: {"error": {"code": "internal_error", ...}}`, no role chunk, no `[DONE]` |
| end | | logs `chat stream ended` with `outcome: failed` | the client's library raises an error |

The hidden basic fact: once the headers are out, the status is already 200 and cannot change. So the only honest way to say "this failed" is a last event in the protocol's own error shape. A stream without `[DONE]` is never complete for an OpenAI client, so it cannot mistake half an answer for a whole one.

Two log lines tell you where it broke. "answer stream ended" is the native side's record. "chat stream ended" is the adapter's. If the native side says `completed` and the adapter says `failed`, the native stream was fine by its own rules and the adapter could not read it. That pattern points at the reader, not the model or the database. Step 6 has a test for exactly this case. In this code the writer and the reader share one rule book, so the break in Step 8 makes both sides fail instead; Block 6 explains what that looked like.

### 4. The new field: which language the server picked

The server already picks a language for every Question: Ukrainian when the Question has more Cyrillic letters than Latin ones, English otherwise. It uses that choice for the abstention message. The adapter uses the same rule to write "Sources" or "Джерела". A native client had no way to know the choice; it could only guess.

The new field puts the choice in the first event:

```text
before: data: {"version":"2","request_id":"3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34"}
after:  data: {"version":"2","request_id":"3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34","language":"en"}
```

It is `en` or `uk`, never `mixed` or `unknown`, because the rule only ever picks those two. It names the abstention message's language. Error messages have only one language, so the field says nothing about them.

| Where | What happens |
|---|---|
| `AnswerStreamer.open` | picks the language and builds the `metadata` event with it |
| `AnswerEventWriter.metadata` | refuses anything but English or Ukrainian |
| `AnswerEventReader` | accepts the field when present, stores it in `StreamedAnswer.language` |
| the OpenAI adapter | reads it through the reader and writes nothing of it |
| `docs/api/README.md` | documents it, with a new client rule |

### 5. Why the version stays `2`, and why the minor number goes up

There were two ways to add the field.

| Choice | What a client that checks the version does | What a client that ignores unknown keys does |
|---|---|---|
| New stream version `3` | stops at the first event: every current client breaks | stops too, because the guide tells it to stop at an unknown version |
| Keep version `2`, add an optional key | reads on | reads on, and can use the field |

The guide from M09-T11 says a client must stop at a version it does not know. So version `3` would stop every client at once. The same guide says an added field raises the minor number, `1.0.0` to `1.1.0`. We follow that rule: the stream stays version `2`, and the contract goes to `1.1.0`.

The hidden basic fact: the project's own reader is strict. Before this lesson, it refused any key it did not know, so the old reader refuses the new stream. That is safe here only because the reader and the writer live in the same code and ship in the same release. A third-party client written the same strict way would break, and the guide now says so out loud. This is the honest cost of the choice: "additive" is only additive for clients that ignore what they do not know. Step 7 adds that rule to the guide.

How the reader stays strict and still accepts both spellings: the field is optional, and when it is empty, the writer leaves the key out instead of writing `"language":null`.

```python
# before, in MetadataData
version: Literal["1", "2"]
request_id: str
```

```python
# after
version: Literal["1", "2"]
request_id: str
# Left out when None, so a stream without it keeps its old spelling.
language: Literal["en", "uk"] | None = Field(
    default=None, exclude_if=lambda value: value is None
)
```

| Bytes on the wire | Before | After |
|---|---|---|
| `{"version":"2","request_id":"…"}` | accepted | accepted, `language` is None |
| `{"version":"2","request_id":"…","language":"en"}` | refused | accepted |
| `{"version":"2","request_id":"…","language":null}` | refused | refused: the writer never spells it this way |
| `{"version":"1","request_id":"…","language":"en"}` | refused | refused: no version 1 server ever sent it |

The reader checks a value by writing it back and comparing the bytes. Without `exclude_if`, reading the old spelling would write it back with `"language":null` added. The bytes would differ, and every old stream would be refused.

An everyday analogy: a form gets a new optional box, "preferred language". Old forms without the box are still valid. A clerk who rejects any form with an unfamiliar box needs to be told about it before the new forms arrive.

### 6. Review finding: the server refused its own first event and called it "cancelled"

The writer and the reader share one set of rules. While preparing this lesson, we broke the reader's rule for the new field on purpose, in a copy of the code. Because the rules are shared, the server's own writer then refused its first event.

| Moment | What the server did | What the log said |
|---|---|---|
| `open` returns | the stream is ready; no event built yet | "answer stream started" |
| headers sent, first event asked for | `writer.metadata(...)` raises `InvalidEventStream` | |
| the error escapes the stream | the connection is cut | "answer stream ended" with `outcome: cancelled`, `failure: None` |

The hidden basic fact: the first event was built inside the stream, after the headers. An `error` event cannot come first, because every stream must start with `metadata`. So there was no protocol-shaped way to report the failure, and the record pretended the client had left.

How bad it is today: small. The server only ever passes English or Ukrainian, so the writer never refuses in practice. But a wrong record is exactly what misleads someone diagnosing a broken stream, and any later change to the first event would hit it.

The fix: build the first event in `open`, before any headers, where failures are already plain HTTP errors.

```python
# before: in _events, after the headers
writer = AnswerEventWriter(plan.request_id)
...
yield writer.metadata()
```

```python
# after: in open, before the headers
language = question_language(question.text)
writer = AnswerEventWriter(request_id)
first = writer.metadata(language=language)
...
# and in _events
yield first
```

| | Before | After |
|---|---|---|
| A refused first event | connection cut after a 200 | HTTP 500 `internal_error`, in the native or OpenAI error shape |
| The record | `cancelled`, no failure | `failed`, `InvalidEventStream` |
| Everything after the first event | unchanged | unchanged |

### 7. Replay, cancellation, and an authorization change

- **Replay:** a stream cannot be resumed. A client that asks again gets a new request, a new paid model call, and a new audit record. The new field changes nothing here.
- **Cancellation:** closing the OpenAI stream closes the native stream, so the model stops, as before. A failure before the first event is now an HTTP error, so there is nothing to cancel.
- **Authorization change:** both doors check the token and the role before reading the body, and both pass the same reader to the workflow. Step 6's test checks that the reader is the same object for all three requests.

### 8. Known limits

- **The adapter picks the language itself.** It still calls `question_language` on the Question, instead of reading `StreamedAnswer.language`. Both run the same function on the same text, so they agree, and a test checks it. Reading it from the stream would remove the duplicate.
- **Strict third-party clients break.** A client that refuses unknown keys stops at `1.1.0`. The guide's new rule tells clients not to do that; it cannot make old ones change.
- **The example stream in the guide is edited by hand.** It was captured live in M09-T11. Step 7 adds `"language":"en"` to it, and the optional Step 9 lets you recapture it.

## Step-by-step

Run every command from the repository root. For the integration suite in Step 10, set the test database URL in your terminal:

```bash
export KNOWLEDGE_SERVICE_TEST_DATABASE_URL="$(uv run python scripts/test_database_url.py)"
```

Run only one integration command against this database at a time.

### Step 1 — No coding in this step: write the invariant and your predictions

Before changing anything, write down what must be true and what you expect to see. You check the predictions in Steps 6, 8, and 10.

Create `docs/evidence/M09-T12-product-interface-gate.md`:

```markdown
# M09-T12 — Product-interface gate evidence

## Invariant

Both transports, `POST /v1/questions` and `POST /openai/v1/chat/completions`
with or without `stream`, call `AnswerStreamer.open` exactly once per
request with the same Question, reader, and request ID; the answer, the
abstention, and the failure are decided only there. The adapter is a client
of the native stream: it reads it with `AnswerEventReader` and decides
nothing. A native-only field reaches native clients and changes no byte an
OpenAI client receives, and every stream written before it still reads.

## Owners

- What to answer, and the audit record: `AnswerStreamer` (`answering.streaming`).
- The stream's rules, for writer and reader: `answering.events`.
- Translation to OpenAI's shapes: `compatibility.chat` and `compatibility.chat_stream`.
- Token, role, and rate limit, before the body: the routes in `app.py`.
- Retries: the client, only when the error says `"retry":"caller"`; the
  adapter never retries.

## Expected failing check

Before the change, `uv run pytest tests/test_product_interface_gate.py -q`
fails with `file or directory not found`, because the file does not exist.

## Predictions

- The reader's rule for `language` is broken so that it refuses the field on every stream. How many unit tests fail:
- The server forgets to pass the language. How many fail:
- In the broken-reader drill, what does "answer stream ended" say:
- Does `docs/api/openapi.json` change, and how:

## Native versus compatible

## Adapter flow

## Broken stream

## New native field

## Design

## Verification

## Review

## Decision

## Reflection
```

**Check:** run the expected failing check and see `ERROR: file or directory not found: tests/test_product_interface_gate.py`. Each prediction has your answer after the colon.

### Step 2 — No coding in this step: explain native versus compatible

This step puts Block 1 and Block 2 in your own words. Explaining them is part of what the gate tests.

**Action:** under `## Native versus compatible` in the evidence file, write three short paragraphs:

1. What each door accepts and returns, using the table in Block 1.
2. Why the adapter calls `AnswerStreamer.open` and reads the native stream, instead of calling the model itself. Name two things that would drift if it did not.
3. Why the adapter holds the text until the decision, using Block 2's example.

**Check:** someone who has not read the code could say, from your paragraphs alone, which door shows Citations as data and why an OpenAI client sees its first words later.

### Step 3 — No coding in this step: redraw the adapter flow

The architecture document has a sequence diagram for the native stream but none for the adapter. This step adds one, as built.

**Action 1:** in `docs/architecture.md`, find the end of the `### Answering` diagram: the line `    Note over API,User: Before the headers a failure is an HTTP error, with Retry-After for 503 or 429. After them it is one error event.` and the closing fence after it. Right after that fence, add:

````markdown
#### OpenAI-compatible chat as built in M09

The adapter is a client of the native stream. It opens the same
`AnswerStreamer` as `POST /v1/questions`, reads its events with the
service's own strict `AnswerEventReader`, and only then writes
OpenAI's shapes. The native workflow never learns that the caller
speaks OpenAI.

```mermaid
sequenceDiagram
    participant Client as OpenAI client (Open WebUI)
    participant Adapter as /openai/v1/chat/completions
    participant Streamer as AnswerStreamer (native workflow)
    participant Reader as AnswerEventReader
    Client->>Adapter: model, messages, stream, bearer token
    Adapter->>Adapter: token, ask_questions role, rate limit, then the body
    Adapter->>Adapter: chat_request and question_of: refuse what it cannot honour, newest user message as the Question
    Adapter->>Streamer: open(Question, reader, request_id), exactly as the native route
    Streamer-->>Adapter: native events: metadata (version, request_id, language), text_delta, checking, citation, usage, completion or error
    Adapter->>Reader: feed every event
    alt stream: true
        Adapter-->>Client: role chunk as soon as metadata arrives
        Reader-->>Adapter: StreamedAnswer once the terminal event is read
        alt answered or abstained
            Adapter-->>Client: one content chunk (text with Sources, or the fixed message), stop chunk, usage chunk if asked, [DONE]
        else failed, cut off, or refused by the reader
            Adapter-->>Client: data {"error": ...} and no [DONE]
        end
    else stream: false
        Reader-->>Adapter: StreamedAnswer
        alt answered or abstained
            Adapter-->>Client: 200 chat.completion with the same text and usage
        else failed
            Adapter-->>Client: HTTP error in OpenAI's shape with the native code
        end
    end
    Note over Adapter,Reader: The native language field is read and dropped here: no OpenAI byte carries it.
```
````

Read the diagram against the code as you add it. The order of checks is in `create_chat_completion` in `src/knowledge_service/app.py`; the chunks are in `ChatChunkStream._translated` in `src/knowledge_service/compatibility/chat_stream.py`.

**Action 2:** under `## Adapter flow` in the evidence file, write one sentence: where the adapter's flow and the native flow are the same, and where they split.

**Check:** `make docs-check` passes. Each arrow in the diagram names a function or a message you can find in the code.

### Step 4 — Coding step: the field in the stream's rules

**In plain words:** this change teaches the stream's rule book about the new field. The writer learns to put the language in the first event, and to refuse a language it cannot name. The reader learns to accept the field, to remember it in the rebuilt Answer, and to refuse it in any spelling the writer would not use. Streams without the field read exactly as before.

| Part | What it does |
|---|---|
| module docstring | describes the field and the "added field keeps the version" rule |
| `_NAMED` | the two languages the stream may name, as their codes |
| `MetadataData.language` | the optional field, left out of the bytes when empty |
| `StreamedAnswer.language` | the language a client rebuilt, None from an older server |
| `_Rules` | stores it; refuses it on a version 1 stream |
| `AnswerEventWriter.metadata` | takes `language`, refuses anything but English or Ukrainian |

All edits are in `src/knowledge_service/answering/events.py`.

**4a.** In the module docstring, replace the `metadata first` bullet:

```text
- **`metadata` first.** Exactly once: the protocol version and the
  request ID. A request that fails before it is an HTTP error, not a
  stream.
```

with:

```text
- **`metadata` first.** Exactly once: the protocol version, the
  request ID, and, from servers since M09-T12, the `language` the server
  picked for the Question, `en` or `uk`, which an abstention's message
  is written in. Error messages have one language. A request that fails
  before it is an HTTP error, not a stream.
- **An added field keeps the version.** `language` is optional for the
  reader, so a stream from an older server still reads, and a client
  that ignores keys it does not know reads the new one. This reader
  accepts only the writer's spelling, so it learned the field in the
  same release as the writer. A version `1` stream with `language` is
  refused: no such server existed.
```

**4b.** After `MAX_TOKENS = 2**53 - 1`, add the two languages the stream may name. A dictionary gives each one its exact code, which the type checker can see:

```python
# The languages `question_language` picks for a Question, as the stream names them.
_NAMED: dict[Language, Literal["en", "uk"]] = {
    Language.ENGLISH: "en",
    Language.UKRAINIAN: "uk",
}
```

**4c.** Replace `MetadataData` with:

```python
class MetadataData(BaseModel):
    """The first event: which protocol, which request, and which language."""

    model_config = _STRICT

    version: Literal["1", "2"]
    request_id: str
    # Left out when None, so a stream without it keeps its old spelling.
    language: Literal["en", "uk"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
```

`exclude_if` is a Pydantic option (2.11 and later; this project has 2.13): when it returns True for a value, `model_dump` leaves the key out. Block 5 explains why that keeps old streams readable.

**4d.** In `StreamedAnswer`, extend the docstring and add the field last. It has a default, so code that builds a `StreamedAnswer` without it keeps working:

```python
    `text` and `citations` are empty unless `ANSWERED`; `message` is the
    fixed message to show instead when `ABSTAINED` or `FAILED`. `language`
    is the one `metadata` named; None from a server that named none.
    """
```

```python
    message: str | None = field(repr=False)
    language: Language | None = None
```

**4e.** In `_Rules.__init__`, after `self.request_id: UUID | None = None`, add:

```python
        self.language: Language | None = None
```

In `_Rules._take`, replace the `MetadataData` case with:

```python
            case MetadataData():
                # Version 1 had no such field.
                if data.version == _FIRST_VERSION and data.language is not None:
                    raise InvalidEventStream(StreamDefect.MALFORMED)
                self.request_id = _request_id(data.request_id)
                self.version = data.version
                if data.language is not None:
                    self.language = Language(data.language)
```

In `_Rules._result`, pass it on, after `message=message,`:

```python
            language=self.language,
```

**4f.** Replace `AnswerEventWriter.metadata` with:

```python
    def metadata(self, *, language: Language | None = None) -> bytes:
        """The first event; the server always names the `language`.

        Without one it is spelled as servers wrote it before M09-T12.
        """
        named: Literal["en", "uk"] | None = None
        if language is not None:
            if type(language) is not Language or language not in _NAMED:
                raise InvalidEventStream(StreamDefect.MALFORMED)
            named = _NAMED[language]
        return self._write(
            EventName.METADATA,
            lambda: MetadataData(
                version=EVENT_PROTOCOL_VERSION,
                request_id=str(self._request_id),
                language=named,
            ),
        )
```

The check runs before `_write`, so a refused call changes nothing and the next call is still event 0. `type(language) is not Language` refuses the plain string `"en"` as well: only the server's own value is trusted. The argument is keyword-only and optional, so the 17 existing tests that call `writer.metadata()` keep writing the old spelling.

**Check:**

```bash
uv run pytest tests/test_answer_events.py tests/test_compatible_chat_stream.py -q
uv run pyright src/knowledge_service/answering/events.py
```

Every test passes: nothing that worked before has changed. Pyright reports `0 errors`.

### Step 5 — Coding step: the server names the language, before the headers

**In plain words:** this change makes the server actually send the field. It also moves the building of the first event to before the response starts. If that event is ever refused, the client then gets a normal error response and the log says the request failed. Without the move, the connection would be cut and the log would say the client left.

| Part | What it does |
|---|---|
| `open` | picks the language, builds the writer and the first event, inside the block whose failures are HTTP errors |
| `_Plan` | takes the language computed once |
| `_events` | receives the writer and the first event, and sends the event first |

All edits are in `src/knowledge_service/answering/streaming.py`, in `AnswerStreamer`.

**5a.** In `open`, at the end of the `try` block, after:

```python
            if context is not None:
                span.evidence = tuple(item.text for item in context.evidence.items)
```

add:

```python
            language = question_language(question.text)
            # The first event is built before the headers, so a refusal is
            # still an HTTP error, recorded as failed, not a broken stream.
            writer = AnswerEventWriter(request_id)
            first = writer.metadata(language=language)
```

**5b.** In the `_Plan(...)` call below, replace `language=question_language(question.text),` with:

```python
            language=language,
```

and replace the return line with:

```python
        return AnswerStream(self._events(plan, writer, first, span), span)
```

**5c.** Replace the start of `_events`:

```python
    async def _events(self, plan: _Plan, span: _Span) -> AsyncGenerator[bytes]:
        writer = AnswerEventWriter(plan.request_id)
        finished: FinishedAnswer | None = None
```

with:

```python
    async def _events(
        self, plan: _Plan, writer: AnswerEventWriter, first: bytes, span: _Span
    ) -> AsyncGenerator[bytes]:
        finished: FinishedAnswer | None = None
```

and, a few lines below, replace `yield writer.metadata()` with:

```python
            yield first
```

The `except Exception` block that already follows the `try` in `open` handles a refused first event: it classifies the error, records the stream as `failed`, and raises. Each route already turns that into an HTTP error, so no route changes.

**Check:**

```bash
uv run pytest tests/test_streaming.py tests/test_stream_failures.py tests/test_answering_gate.py tests/test_compatible_chat.py tests/test_compatible_chat_stream.py -q
```

Every test passes. These suites rebuild the stream with the reader, so they prove the server's new first event still reads.

### Step 6 — Coding step: the gate tests

**In plain words:** this file holds the gate's promises as tests. It checks that the server names the right language, that every spelling the writer would not use is refused, and that old streams still read. It checks that an OpenAI client gets the same bytes with or without the field, and that all three ways of asking reach the one workflow once. Finally, it checks what a broken stream looks like from the adapter's side, and that a refused first event is an error response recorded as failed.

| Group | What it proves |
|---|---|
| The field, on the native stream | English and Ukrainian named correctly; version stays `2`; old streams read; ten wrong spellings refused; the writer refuses what it cannot name; the field reads however the bytes are split |
| The OpenAI adapter, unchanged | streamed chunks and the non-stream completion are byte-identical with or without the field |
| Both transports, one workflow | three requests, three `open` calls, same text, request IDs, and reader; the same Answer on both doors; the language matches the "Джерела" heading; the word `language` never reaches an OpenAI client |
| Diagnose a broken stream | a refused first event gives one error event, no `[DONE]`, and both log lines; the error never quotes the value; a first event the writer refuses is an HTTP 500 recorded as failed |

`Opened` is the real `AnswerStreamer` from `test_streaming.streamer`, with an `open` that writes down what it was asked before doing the real work. It reuses the parts `streamer` wires instead of repeating them.

Create `tests/test_product_interface_gate.py`:

```python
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
```

**Check:**

```bash
uv run pytest tests/test_product_interface_gate.py -q
```

You see `32 passed`. To see that the last test protects Step 5, undo Step 5 for a moment (`git stash push src/knowledge_service/answering/streaming.py`), run `uv run pytest tests/test_product_interface_gate.py -q -k first_event`, and see `2 failed`. Bring it back with `git stash pop` and see `32 passed` again. Under `## Verification`, note both counts.

### Step 7 — Coding step: the published contract

**In plain words:** the field is part of the public contract, so the contract's version, its guide, and its tests must say so. The version goes from `1.0.0` to `1.1.0`, because a field was added. The guide shows the field in the example streams and gains a fifth rule for clients: ignore fields you do not know. The architecture document says what the field is and why the adapter drops it.

**7a.** In `src/knowledge_service/api_routes.py`, change:

```python
API_VERSION = "1.0.0"
```

to:

```python
API_VERSION = "1.1.0"
```

Then regenerate the contract file:

```bash
make openapi
git diff docs/api/openapi.json
```

The diff is one line, `"version": "1.0.0"` to `"version": "1.1.0"`. The stream's events are not in OpenAPI (a known limit of M09-T11), so nothing else moves.

**7b.** In `docs/api/README.md`:

- In the second paragraph, change `version `1.0.0`` to `version `1.1.0``.
- In both example streams, `answer-stream` and `error-stream`, add the field to the `metadata` line. The first becomes:

```text
data: {"version":"2","request_id":"3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34","language":"en"}
```

and the second:

```text
data: {"version":"2","request_id":"6f1c2b8e-4d3a-4b5e-9c7d-2a1b3c4d5e6f","language":"en"}
```

- In the events table, replace the `metadata` row with:

```markdown
| `metadata` | exactly 1, first | the protocol `version` (`"2"`), the `request_id`, and the `language` picked for the Question, `"en"` or `"uk"`: an abstention's `message` is in it |
```

- Replace `A client must follow four rules:` and the first rule with:

```markdown
A client must follow five rules:

- **Check the version.** Stop at a `metadata` version you do not know.
- **Ignore fields you do not know.** A new field inside an event keeps the
  version and raises the API's minor number. `language` came this way in
  `1.1.0`; a server older than that sends no `language`. A client that
  refuses unknown fields stops at such a change.
```

**7c.** In `tests/test_api_contract.py`, add the import after the `AuthenticationError` import:

```python
from knowledge_service.language import Language
```

and, in `test_the_example_answer_stream_is_one_a_client_reads_as_answered`, after the `version` assertion:

```python
    assert answer.language is Language.ENGLISH
```

**7d.** In `docs/architecture.md`:

- In the `API_VERSION` sentence, change `` (`1.0.0`, `` to `` (`1.1.0`, ``.
- At the end of the paragraph that ends `failure has no list.` (the Citations-as-Markdown paragraph of the adapter section), add a new paragraph:

```markdown
The native `metadata` event names the `language` the server picked for
the Question, `en` or `uk` (M09-T12): an abstention's message is in it;
error messages have one language. It is a native field: the adapter
reads it and writes nothing of it, so an OpenAI client receives the same
bytes with or without it. An added field keeps the stream's `version`
`2` and raises the API's minor number, on the rule that a client ignores
fields it does not know. `AnswerEventReader` accepts only the writer's
spelling, so it changes in the same release as the writer; a client
built the same strict way must upgrade too.
```

**Check:**

```bash
uv run pytest tests/test_api_contract.py -q
make docs-check
```

Both pass. The contract test now fails if the guide's example stream loses the field, or if `openapi.json` and the app disagree.

### Step 8 — No coding in this step: diagnose a broken stream, and break it on purpose

This step does what Block 3 described: it breaks the stream, reads the logs, and finds the cause. Then it breaks three other lines, to see which test protects each.

**Action 1 — a small diagnosis script.** Save this outside the repository, for example as `/tmp/diagnose_stream.py`. It asks one Question on each door over the test fakes, so nothing is paid, and prints the two log records and what each client received:

```python
"""Ask one Question on each door over the test fakes; print what each saw."""

import asyncio
import logging
import re
import sys

sys.path.insert(0, "tests")

from test_compatible_chat import ASK, Recording, post
from test_product_interface_gate import IDS, Opened, app_over, native
from test_streaming import QUESTION


class Show(logging.Handler):
    """Print each record's message and the fields that say how it ended."""

    def emit(self, record: logging.LogRecord) -> None:
        fields: dict[str, object] = {}
        for name in ("answer_stream", "chat_stream"):
            for key in ("outcome", "failure"):
                value = getattr(record, name, {}).get(key, "-")
                if value != "-":
                    fields[key] = value
        print(f"  log: {record.getMessage()} {fields}")


def first_line(body: str) -> str:
    """The first `data:` line of a stream, or the whole body of an error."""
    lines = [line for line in body.splitlines() if line.startswith("data: ")]
    shown = lines[0] if lines else body
    # The creation time changes on every run.
    return re.sub(r'"created":[0-9]+', '"created":...', shown)[:110]


async def main() -> None:
    logger = logging.getLogger("knowledge_service")
    logger.addHandler(Show())
    logger.setLevel(logging.INFO)
    app = app_over(Opened(Recording()))
    print("native POST /v1/questions:")
    response = await native(app, QUESTION.text, IDS[0])
    print(f"  status {response.status_code}: {first_line(response.text)}")
    print("OpenAI POST /openai/v1/chat/completions, stream: true:")
    response = await post(
        app, {**ASK, "stream": True}, headers={"X-Request-ID": IDS[1]}
    )
    print(f"  status {response.status_code}: {first_line(response.text)}")


asyncio.run(main())
```

Run it from the repository root, where it finds `tests/`:

```bash
uv run python /tmp/diagnose_stream.py
```

With the code healthy you see:

```text
native POST /v1/questions:
  log: answer stream started {}
  log: support check finished {}
  log: answer stream ended {'outcome': 'completed', 'failure': None}
  status 200: data: {"version":"2","request_id":"00000000-0000-0000-0000-000000000100","language":"en"}
OpenAI POST /openai/v1/chat/completions, stream: true:
  log: answer stream started {}
  log: support check finished {}
  log: answer stream ended {'outcome': 'completed', 'failure': None}
  log: chat stream ended {'outcome': 'completed'}
  status 200: data: {"id":"chatcmpl-00000000000000000000000000000101","object":"chat.completion.chunk","created":...,"model"
```

The native first event carries `"language":"en"`. Both records say `completed`.

**Action 2 — break the reader.** In `_Rules._take` in `src/knowledge_service/answering/events.py`, change:

```python
                if data.version == _FIRST_VERSION and data.language is not None:
```

to:

```python
                if data.language is not None:
```

Now the rules refuse the field on every stream: the state of a reader that was never taught about it. Run the script again:

```text
native POST /v1/questions:
  log: answer stream started {}
  log: answer stream ended {'outcome': 'failed', 'failure': 'InvalidEventStream'}
  status 500: {"code":"internal_error","message":"An internal error occurred","request_id":"00000000-0000-0000-0000-00000000
OpenAI POST /openai/v1/chat/completions, stream: true:
  log: answer stream started {}
  log: answer stream ended {'outcome': 'failed', 'failure': 'InvalidEventStream'}
  log: chat completion failed: InvalidEventStream {}
  status 500: {"error":{"message":"An internal error occurred","type":"server_error","param":null,"code":"internal_error"}}
```

Read it like Block 3 and Block 6. Neither door got a stream: both got a plain HTTP 500 in their own error shape. On both doors, the native record says `failed` with `InvalidEventStream`, and the adapter adds `chat completion failed: InvalidEventStream`. That points at the event rules, not the model or the database: the server could not even build its own first event, because the writer and the reader share one rule book. Before Step 5, the same break would have cut the connection and recorded `cancelled`.

Run the unit tests with the break in place:

```bash
uv run pytest -m "not integration and not live" -q
```

You see `143 failed, 3961 passed, 999 deselected`. Nearly every test that streams an Answer fails, on both doors. Undo the break.

**Action 3 — three smaller breaks.** Make each change, run the same command, note the count, and undo it before the next.

| Break | Where | Change | Result |
|---|---|---|---|
| The server forgets the field | `streaming.py`, `open` | `first = writer.metadata(language=language)` to `first = writer.metadata()` | `3 failed`: the two language tests and the "Джерела" test |
| `null` spelled out | `events.py`, `MetadataData` | remove `exclude_if=lambda value: value is None` (keep `default=None`) | `2 failed`: the documented text format and the wrong-spellings test |
| The version 1 check removed | `events.py`, `_take` | `if data.version == _FIRST_VERSION and data.language is not None:` to `if False:` | `1 failed`: the wrong-spellings test, case `version-1` |

The second break is the quiet one. The writer now spells an old-style first event with `"language":null`, and the reader accepts it, because it compares with that same writer. A stream from an older server, which has no such key, is now refused. Only the test that pins the documented bytes notices.

**Check:** after the last undo, `uv run pytest -m "not integration and not live" -q` gives `4104 passed, 999 deselected`. Under `## Broken stream`, write the healthy and broken script output, and what in the logs told you where it broke. Under `## Verification`, put the four counts next to your Step 1 predictions.

### Step 9 — No coding in this step: optional live run

This step is optional. It shows the field on the real service with the demo corpus, at the cost of two small model calls. It needs the stack from M09-T08: Keycloak, Redis, the demo database, and an OpenAI key. Stop any API process already running on port 8000, then start yours with `make api` in one terminal.

**Action:** in a second terminal, ask the same Question on both doors:

```bash
API=http://127.0.0.1:8000
TOKEN="$(make -s token WHO=alice)"
curl -s -N -X POST "$API/v1/questions" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"text":"How long does a VPN session last?"}' | head -3
curl -s -X POST "$API/openai/v1/chat/completions" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"model":"knowledge-base","messages":[{"role":"user","content":"How long does a VPN session last?"}]}' | grep -c language
```

**Check:** the native stream's third line is a `metadata` event with `"language":"en"`. The second command prints `0`: the word never reaches the OpenAI response. The API terminal shows two `answer stream started` lines, one per door. Under `## Verification`, note the metadata line and the cost. If the metadata line differs from the guide's example only in its request ID, the hand-edited example in Step 7 is right.

### Step 10 — No coding in this step: gates, evidence, and progress

This step proves the whole repository still works, then records the gate.

**Action 1:** run every gate, one after another:

```bash
make format-check
make lint
make typecheck
make test-unit
make test-integration
make docs-check
git diff --check
```

`make test-unit` gives `4104 passed, 999 deselected`. `make test-integration` gives `991 passed`, the same count as M09-T11, since this lesson adds no integration test. The stream, audit, Citation, and authorization suites read the new first event from streams backed by real PostgreSQL. (When this guide was prepared, a copy without the local Keycloak secrets gave `941 passed, 50 skipped`; the 50 are the Keycloak tests, which run on your machine.)

**Action 2:** fill in the rest of the evidence file:

- `## New native field`: what `language` is, its path (Block 4's table), why the version stays `2` and the minor number rises (Block 5), and the cost for strict clients.
- `## Design`: the changed files.
- `## Verification`: the commands and counts from Steps 4 to 10.
- `## Review`: Block 6 as "what broke, what we do now", the review's two wording fixes (the field names the abstention message's language, not every fixed message; the reader is strict, so "additive" holds only for clients that ignore unknown keys), and the known limits from Block 8.
- `## Decision`: why both doors call one workflow, and what would falsify the design: a transport that answers without `AnswerStreamer.open`, an OpenAI byte that changes with the native field, or an old stream that no longer reads.
- `## Reflection`: your answers to the reflection questions below.

**Action 3:** in `docs/curriculum/PROGRESS.md`, add a `completed` row for M09-T12 with the evidence link, and set the next unblocked task to M10-T01. In the M09-T12 task file, set `status: completed`.

**Check:** all gates pass, and `make docs-check` passes after the record changes.

## Reflection questions

1. Open WebUI shows a finished answer, but the audit record for that request says it failed. Using the two log lines from Block 3, how would you find out which side is right, and what could cause the two to disagree?
2. A user asks a Question, closes the tab, and asks again. How many model calls and audit records does that make, on each door, and why can the second request not continue the first?
3. An administrator removes Alice's `user` role while her OpenAI stream is still running. What happens to that stream, and what happens to her next request on each door?
4. We kept the stream at version `2` and raised the contract to `1.1.0`. Describe a client that this choice breaks, and explain why we still preferred it to version `3`.
5. Suppose the adapter called the model directly instead of opening the native stream. Name two checks it would have to copy, and describe how the copies could quietly drift apart.
6. Which test in this lesson would you run first after changing the `metadata` event again, and why that one?

## Completion checklist

- [ ] The evidence file has the invariant, owners, expected failing check, and your predictions, written before any change.
- [ ] `## Native versus compatible` explains what each door accepts and returns, why the adapter reads the native stream, and why it holds the text.
- [ ] `docs/architecture.md` has the OpenAI-compatible chat diagram, checked against the code.
- [ ] `events.py` writes and reads `language`; old streams still read; Step 4's check passes.
- [ ] `streaming.py` builds the first event in `open`; Step 5's check passes.
- [ ] `tests/test_product_interface_gate.py` gives `32 passed`, and `2 failed` with Step 5 undone.
- [ ] `API_VERSION` is `1.1.0`, `openapi.json` is regenerated, the API guide shows the field and the fifth client rule, and the contract test checks it.
- [ ] The diagnosis script shows healthy and broken output; the four deliberate breaks gave the counts in Step 8.
- [ ] All gates pass.
- [ ] M09-T12 is recorded as completed, and the next task is M10-T01.

When you have done a step, share your code, output, or errors, and I will review them.
