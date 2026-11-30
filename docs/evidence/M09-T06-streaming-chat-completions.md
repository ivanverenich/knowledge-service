# M09-T06 — Streaming chat completions evidence

Completed: 2026-11-30.

## Invariant

An OpenAI client that sends `stream: true` to
`POST /openai/v1/chat/completions` receives exactly what a native client
keeps from the same native event stream, and never text the native client
would replace. The native stream sends text as a draft that an abstention
or an error replaces; an OpenAI client can only append. So the adapter holds
the text until the native terminal event and then sends the Answer's text or
the abstention's fixed message in one content chunk.

## Owners

- Framing, holding, failure events, and the delivery record:
  `src/knowledge_service/compatibility/chat_stream.py` (`ChatChunkStream`,
  `ChatCompletionChunk`, `ChunkChoice`, `DONE`).
- Request options and shared values: `src/knowledge_service/compatibility/chat.py`
  (`StreamOptions`, `question_of`, `completion_id`, `reply_content`,
  `chat_usage`).
- OpenAI's error body without a response:
  `src/knowledge_service/compatibility/models.py` (`compatible_error_body`).
- Order of checks, failures before the headers, 499, SSE headers:
  `src/knowledge_service/app.py` (`create_chat_completion`,
  `chat_stream_error`, `event_stream_headers`).
- Answering, Evidence access, abstention, audit, and the model's 30-second
  deadline: the native workflow (`AnswerStreamer`), unchanged.

## Expected failing check

At `d55997e`, `uv run pytest tests/test_compatible_chat_stream.py -q`:
`no tests ran`, exit code 4; the file did not exist. After Step 2,
`tests/test_compatible_chat.py` gave `2 failed` (the T05 cases that refused
`stream` and `stream_options`), removed in Step 6.

## Predictions and what happened

Drafted by Claude after reading the lesson, so not blind.

| Prediction (Step 1) | Result |
|---|---|
| T05 answers `stream: true` with 400, `unsupported_parameter`, param `stream` | Matches the T05 refusal table and the test removed in Step 6 |
| The text travels in `text_delta` events; the terminal `completion` with `abstain` (or an `error`) tells the native client to replace it with the fixed message | Confirmed by `test_text_a_native_client_replaces_is_never_sent` and `test_an_answer_withdrawn_after_its_text_streams_only_the_message` |
| `EventStreamResponse` calls `aclose()` on its body; that must close the native `AnswerStream`, which closes the model's stream | Confirmed; replacing that close with `pass` fails 2 tests (Step 8) |

## Framing

Every chunk has the same `id` (`chatcmpl-<request id hex>`), `created`, and
`model`; every event is one `data:` line.

| Case | Events |
|---|---|
| Answer | role chunk (`{"role": "assistant", "content": ""}`), content chunk (the text), `{}` with `finish_reason: "stop"`, `[DONE]` |
| Answer, `include_usage: true` | as above, then a chunk with `choices: []` and the billed usage, before `[DONE]` |
| Abstention | as Answer, with the fixed message as content; usage zeros when no model was asked |
| Failure after the headers | role chunk, then `data: {"error": {message, type, param, code}}`, no `[DONE]`; held text never sent; a broken native stream is `internal_error` |
| Failure before the headers | HTTP error in OpenAI's shape (as T05) |

`stream_options` is refused without `stream: true` (400 `invalid_request`,
param `stream_options`); any option but `include_usage` is
`unsupported_parameter`; a wrong type is `invalid_request`.

## Cancellation and replay

- Client leaves before the native stream opens: 499; the search is cancelled
  and the model is never asked.
- Client leaves while the model writes: `ChatChunkStream.aclose` closes the
  native stream, the model's stream is closed, and both records say
  `cancelled`.
- Client leaves while the held text is written: the native record says
  `completed` (it set that before `yield completion`, a contract pinned by an
  earlier test); the adapter's "chat stream ended" record says `cancelled`.
  The adapter sets `completed` only after `yield DONE`, so only once the
  consumer came back for more.
- Replay: nothing is stored by the adapter; a repeated request is a new
  Question with a new audit record.

## External calls

The adapter makes none of its own. Search and model calls are the native
workflow's, bounded by its 30-second deadline.

## Deliberate breaks

`PYTHONDONTWRITEBYTECODE=1 uv run pytest -p no:cacheprovider
tests/test_compatible_chat.py tests/test_compatible_chat_stream.py
tests/test_app_authentication.py -q`, each restored from a saved copy:

| Break | Result |
|---|---|
| Send `text_delta` text live, final content only when not answered | 5 failed, 397 passed |
| `yield DONE` after the error event | 4 failed, 398 passed |
| `aclose` does not close the native stream | 2 failed, 400 passed |
| `outcome = "completed"` above `yield DONE` | 1 failed, 401 passed |
| Restored | 402 passed |

All four match the lesson's predictions.

## Gates

| Gate | Result |
|---|---|
| `uv run pytest tests/test_compatible_chat_stream.py -q` | 36 passed |
| `uv run pytest tests/test_compatible_chat.py -q` | 62 passed |
| `uv run ruff format --check .` | 379 files already formatted |
| `uv run ruff check .` | All checks passed |
| `uv run pyright` | 0 errors |
| `make docs-check` | exit 0 |
| `make test-unit` | 3849 passed |
| `make test-integration` | 952 passed (Postgres, Keycloak, Redis up) |
| `git diff --cached --check` | clean |
| `uv run pre-commit run` | every hook passed on the staged files |

## Security and privacy

Logs carry only an exception type name, or the completion ID and outcome;
never question, answer, or provider text. Error events use the fixed public
codes and messages of `failure_refusal`. Answer text cannot forge framing:
it is JSON-encoded, so every line break is escaped (Hypothesis and a fixed
hostile text check this). The bearer and `ask_questions` checks run before
the body is read, as in T05.

## Review

At completion two independent reviewers checked the staged change against
`d55997e`, one for repository standards and one for the task and lesson.
Neither found a blocking issue in the code; the spec reviewer's only gap was
this evidence file. Non-blocking observations, left as they are because the
code follows the lesson:

- `ChunkChoice.delta` is a plain `dict[str, str]` and `_end` takes any
  `str`; a typed delta model and a `Literal` outcome would let pyright catch
  a misspelt key or outcome.
- The role-chunk `yield` sits inside `except Exception`, so an exception
  thrown into the generator by a consumer would be logged as an unusable
  native stream. Starlette never does this.
- The stream branch of `create_chat_completion` repeats the native route's
  open / 499 / failure block; a shared helper could remove it.
- If a client leaves right after the error event was written, the record
  says `cancelled`, not `failed`; the module docstring states this, the
  architecture text is shorter.

## Known limits

- No bytes are sent while the text is held; a proxy that cuts idle
  connections in under 30 seconds could cut the stream (no `: keep-alive`
  comments yet).
- Through the adapter the answer does not appear as it is typed; the native
  API still streams live.
- No citations in the chunks (M09-T07).
- A follow-up is still answered as a standalone Question.
- No production entry point builds the app yet.

## What would falsify the design

Any byte of text the native client would replace reaching an OpenAI client;
a failed stream ending with `[DONE]`; a rebuilt text different from the
native client's; a model that keeps generating after the client left; a
"chat stream ended" record saying `completed` when `[DONE]` was not taken.

## Reflection

Drafted by Claude at the learner's request; the learner should rewrite it in
their own words.

The two protocols disagree about what streamed text means: natively it is a
draft the final event may replace, in OpenAI's protocol every delta is final.
Forwarding deltas would show users claims the support check later rejected,
and keep them in Open WebUI's history. Holding the text trades the "typing"
effect for that guarantee. Once the 200 is out, a failure can only travel
inside the stream, so it is an error event without `[DONE]`. And because the
native stream's record describes what the adapter read, not what the client
received, the adapter keeps its own record of delivery instead of changing a
native contract an earlier lesson pinned.
