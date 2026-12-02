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

- The reader's rule for `language` is broken so that it refuses the field on every stream. How many unit tests fail: most streaming tests on both doors, on the order of 100+, because the server cannot even write its own first event.
- The server forgets to pass the language. How many fail: a handful, only the gate tests that check the field (about 3).
- In the broken-reader drill, what does "answer stream ended" say: `failed` with `InvalidEventStream`, since the first event is now built before the headers.
- Does `docs/api/openapi.json` change, and how: one line, `info.version` 1.0.0 to 1.1.0; stream events are not in OpenAPI.

## Native versus compatible

`POST /v1/questions` takes `{"text": "..."}` and returns the native event
stream: `metadata`, `text_delta` as the model writes, `checking`, one
`citation` event per source as data, `usage`, and `completion` (answer or
abstain with its fixed message) or `error`. `POST /openai/v1/chat/completions`
takes `model`, `messages`, and a few options, refuses anything else by name,
and returns OpenAI's shapes: one chunk with the whole text and a Markdown
"Sources" list at the end, the fixed message as the text when it abstains,
and `data: {"error": ...}` with no `[DONE]` when it fails after the headers.

The adapter calls `AnswerStreamer.open` and reads the native stream with the
same strict `AnswerEventReader` the tests use, so authorization, retrieval,
the abstention policy, Citation checks, and the audit record live in one
place. A door that called the model itself would need its own copy of the
abstention policy and of the audit record, and the copies would drift: one
door might answer what the other refuses, or a request might go unaudited.

The adapter holds the text until the decision because an OpenAI client
cannot take text back. If the model writes "You get 99 days" and the policy
then abstains, the native client swaps the streamed text for the fixed
message; Open WebUI would already have shown the unsupported claim. So the
adapter sends only the role chunk until the terminal event, and the OpenAI
client sees its first words later than the native client.

## Adapter flow

The two flows are the same up to and including `AnswerStreamer.open` and
every event it writes; they part only after the reader, where the adapter
turns a finished `StreamedAnswer` into one content chunk (or one error
event) instead of passing each event on. The diagram is in
`docs/architecture.md` under "OpenAI-compatible chat as built in M09".

## Broken stream

Drill script (`diagnose_stream.py`, kept outside the repository), healthy:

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

With the reader's rule broken (`if data.language is not None:`):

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

What pointed at the cause: the native record says `failed` with
`InvalidEventStream` and no `support check finished` line, so the failure
came before any model or database work, in the event rules. Writer and
reader share one rule book, so the server could not build its own first
event, and both doors got a plain HTTP 500 in their own error shape. Before
Step 5 the same break would have cut the connection after 200 and recorded
`cancelled`.

## New native field

`language` in the first `metadata` event names the language the server
picked for the Question, `en` or `uk` (more Cyrillic than Latin letters
gives `uk`), the language an abstention's message is written in. Error
messages have one language, so it says nothing about them.

| Where | What happens |
|---|---|
| `AnswerStreamer.open` | picks the language and builds the `metadata` event with it, before the headers |
| `AnswerEventWriter.metadata` | refuses anything but `Language.ENGLISH` or `Language.UKRAINIAN` |
| `AnswerEventReader` | accepts the field when present, keeps it in `StreamedAnswer.language`; refuses it in a version `1` stream and refuses `null` |
| OpenAI adapter | reads it through the reader and writes nothing of it |
| `docs/api/README.md` | documents it and the fifth client rule |

The stream stays version `2` because the guide tells clients to stop at a
version they do not know, so `3` would stop every client at once; an added
field raises the contract's minor number, `1.0.0` to `1.1.0`. The cost:
"additive" holds only for clients that ignore unknown keys. A third-party
client as strict as our own reader stops at `1.1.0`; ours is safe only
because writer and reader ship in the same release.

## Design

- `src/knowledge_service/answering/events.py`: `_NAMED`, `MetadataData.language`
  (`exclude_if` when None), `StreamedAnswer.language`, `_Rules` keeps and
  checks it, `AnswerEventWriter.metadata(language=...)`.
- `src/knowledge_service/answering/streaming.py`: `open` builds the writer
  and first event before the headers; `_events` yields it.
- `tests/test_product_interface_gate.py`: 32 gate tests.
- `src/knowledge_service/api_routes.py`: `API_VERSION = "1.1.0"`;
  `docs/api/openapi.json` regenerated (one line).
- `docs/api/README.md`: version, the field in both example streams and the
  event table, five client rules.
- `tests/test_api_contract.py`: the example answer stream names English.
- `docs/architecture.md`: adapter sequence diagram, the field's paragraph,
  version `1.1.0`.

## Verification

| Check | Result |
|---|---|
| Expected failing check before the change | `ERROR: file or directory not found: tests/test_product_interface_gate.py` |
| Step 4: `test_answer_events.py`, `test_compatible_chat_stream.py`; pyright on `events.py` | 118 passed; 0 errors |
| Step 5: streaming, stream failures, answering gate, compatible chat (5 files) | 226 passed |
| Step 6: `test_product_interface_gate.py` | 32 passed; with Step 5 stashed, `-k first_event` 2 failed; restored 32 passed |
| Step 7: `test_api_contract.py`; `make docs-check`; `git diff docs/api/openapi.json` | 16 passed; pass; one line, `1.0.0` to `1.1.0` |
| Step 8 break: reader refuses `language` everywhere | 143 failed, 3961 passed (predicted: 100+) |
| Step 8 break: server forgets the field | 3 failed (predicted: about 3) |
| Step 8 break: `exclude_if` removed | 2 failed: documented text format, `null` spelling |
| Step 8 break: version 1 check removed | 1 failed: `version-1` spelling |
| After restoring | 4104 passed, 999 deselected |
| Step 9 optional live run | skipped: costs paid model calls and needs the full stack |
| Step 10: `make format-check`, `lint`, `typecheck` | pass, pass, 0 errors |
| Step 10: `make test-unit` | 4104 passed, 999 deselected |
| Step 10: `make test-integration` | 991 passed |
| Step 10: `make docs-check`, `git diff --check` | pass, clean |

Predictions vs results: the broken-reader count (143) and the
"answer stream ended" outcome (`failed`, `InvalidEventStream`) and the
OpenAPI change (one line) matched; the forgotten-field count (3) matched.

## Review

What broke: the first event was built inside the stream, after the
headers. When the writer refused it, no `error` event could come first, so
the connection dropped after 200 and the record said `cancelled` with no
failure. What we do now: `open` builds the writer and the first event
before the headers, so a refusal is an HTTP 500 recorded as `failed`,
`InvalidEventStream`.

Two wording fixes from review: the field names the language of an
abstention's message, not of every fixed message (errors have one
language); and because our reader is strict, "additive" holds only for
clients that ignore unknown keys, which the guide now says.

Known limits: the adapter still calls `question_language` itself instead
of reading `StreamedAnswer.language` (a test checks they agree); strict
third-party clients break at `1.1.0`; the guide's example stream was
edited by hand, not re-recorded (Step 9 skipped).

## Decision

Both doors call one workflow so that what to answer, when to abstain, which
Citations stand, and what is audited are decided in exactly one place; the
adapter only translates. The design would be falsified by a transport that
answers without `AnswerStreamer.open`, by an OpenAI byte that changes along
with a native-only field, or by a stream written before the field that no
longer reads. The gate tests check each of these.

## Reflection

1. Compare "answer stream ended" (native) with "chat stream ended"
   (adapter) for the request ID. If native says `completed` and the
   adapter `failed`, the native stream was valid and the adapter could not
   read or forward it; the audit sides with the adapter's failure only if
   it was written on the adapter's outcome. They diverge when the reader
   refuses a valid stream or the client connection breaks mid-forward.
2. Two model calls and two audit records on each door: a stream cannot be
   resumed, there is no stored half-answer to continue, and the second
   request has its own request ID.
3. The running stream finishes: the token and role were checked before the
   body, and nothing rechecks mid-stream. Her next request on either door
   is refused with 403 before the body is read.
4. A client that refuses unknown keys, like our own `AnswerEventReader`,
   stops at `1.1.0`. Version `3` would have stopped every client, strict or
   tolerant, because the guide says to stop at an unknown version.
5. The abstention policy and the audit record (also authorization and
   Citation checks). A copy could, for example, abstain on a different
   threshold or skip auditing failures, and nothing would show it until
   the doors answered the same Question differently.
6. `test_product_interface_gate.py`: it pins the field on the native stream,
   the unchanged OpenAI bytes, and every refused spelling in one fast file.

Claude implemented Steps 1–8 and 10 at the learner's request and drafted
the predictions (not blind), decision, and reflection, which the learner
should rewrite in their own words.
