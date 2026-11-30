# M09-T05 — Chat completions evidence

## Invariant

`POST /openai/v1/chat/completions` asks the native Question workflow exactly
one Question: the newest user message. Earlier messages are checked for role,
count, and size, then dropped; no text the client wrote in them reaches the
search or the model. Every other part of the request is either honoured or
refused with OpenAI's error shape and the parameter's name, never silently
ignored. A completion is sent only for an Answer or an abstention; a failure
is an HTTP error, never a 200 with part of an answer.

## Owners

- Translation (request in, completion out, refusals, limits):
  `src/knowledge_service/compatibility/chat.py` (`ChatRequest`,
  `chat_request`, `question_of`, `chat_completion`, `ChatRefusal`, `_param`).
- Order of checks, body limit, cancellation, and failure mapping:
  `src/knowledge_service/app.py` (`create_chat_completion`,
  `compatible_caller`, `read_bytes`, `_unless_client_leaves`,
  `answer_failure_refusal`, `TOO_LARGE`, `ANSWERING_UNAVAILABLE`).
- OpenAI's error body with `param`, and the 413/429 types:
  `src/knowledge_service/compatibility/models.py` (`compatible_error`).
- Answer, Evidence access, abstention, audit record, deadlines: the native
  workflow (`AnswerStreamer`, M06/M07), unchanged.

## Expected failing check

Before the change, at `143d08b`:

- `uv run pytest tests/test_compatible_chat.py -q`: `no tests ran`, the file
  did not exist.
- After the route was added but before it was listed,
  `uv run pytest tests/test_app_authentication.py -q`: `1 failed, 286 passed`,
  exactly `test_every_route_the_app_serves_is_listed_with_its_operation`.

## Predictions and what happened

| Prediction (step 1) | Result |
|---|---|
| An OpenAI client posting to the missing route gets an OpenAI-shaped 404, since M09-T04 shapes every error under the prefix | Observed on `143d08b`: `404 {"error": {"message": "No such resource", "type": "invalid_request_error", "param": null, "code": "not_found"}}` |
| The role-table test fails first, because it lists every served route | Exactly that one test failed |
| A Pydantic model without `extra="forbid"` drops `"temperature": 0` and answers 200 | Confirmed by the second deliberate break: 11 tests fail, the parameter tests among them |

## Refusals

| Situation | Status | `code` | `type` | `param` |
|---|---|---|---|---|
| no or bad token | 401 | `unauthenticated` | `authentication_error` | null |
| no `user` role (body not read) | 403 | `forbidden` | `permission_error` | null |
| body over 1 MiB, with or without a length | 413 | `request_too_large` | `invalid_request_error` | null |
| not JSON, missing or wrong-typed field, too many messages, earlier message over 16,000 chars | 400 | `invalid_request` | `invalid_request_error` | field, e.g. `messages`, `n`, `messages[0].content` |
| unknown parameter (`temperature`, `tools`, ..., a message's `name`) | 400 | `unsupported_parameter` | `invalid_request_error` | its name, or null if not a plain identifier |
| `stream: true`, `n` other than 1 | 400 | `unsupported_parameter` | `invalid_request_error` | `stream` / `n` |
| role `system`, `developer`, `tool`, anything but `user`/`assistant` | 400 | `unsupported_message_role` | `invalid_request_error` | `messages[i].role` |
| chat ends with an assistant message | 400 | `invalid_request` | `invalid_request_error` | `messages[i].role` |
| question empty, over 4,000 chars, NUL, or nothing visible (U+200B and similar) | 400 | `invalid_question` | `invalid_request_error` | `messages[i].content` |
| any model ID but the configured one | 404 | `model_not_found` | `invalid_request_error` | `model` |
| model rate-limited after the stream began | 429 + `Retry-After` | `capacity_exceeded` | `rate_limit_error` | null |
| search fails before the stream | 5xx | native code | `server_error` | null |
| no answering configured | 503 | `answering_unavailable` | `server_error` | null |

Every refusal before the search runs leaves the search uncalled (the tests
check `source.questions == []`). Messages are fixed; no provider text reaches
the client.

## Cancellation and replay

- A client that leaves while sending the body gets 499 and nothing runs
  (`test_a_client_that_leaves_while_sending_is_a_499`).
- A client that leaves while the answer is produced: `_unless_client_leaves`
  cancels the work, the search is cancelled, the model is never asked, the
  route answers 499, and the native stream record ends `cancelled`
  (`test_a_client_that_leaves_while_waiting_cancels_the_answer`, added at
  completion review).
- Replay: the adapter stores nothing. The same request again is a new
  Question with a new audit record, as on the native route.

## External calls

The adapter makes none of its own. The search and model calls are the native
workflow's, bounded by its deadlines; the bearer check is M07's.

## Deliberate breaks

Run with `PYTHONDONTWRITEBYTECODE=1 uv run pytest -p no:cacheprovider
tests/test_compatible_chat.py tests/test_app_authentication.py -q`, each
restored from an in-memory copy:

| Break | Result |
|---|---|
| Ask the whole chat (`"\n".join(...)` of every message) | 3 failed, 365 passed |
| `extra="ignore"` on `ChatRequest` | 11 failed, 357 passed |
| Remove `require(..., ASK_QUESTIONS)` from `compatible_caller` | 19 failed, 349 passed |
| Restored | 368 passed |

The guide predicted 2/11/19 for its 62 tests. The first break now fails one
more test: the new upper-bound test sends a chat whose joined text exceeds
the Question limit.

## Gates

| Gate | Result |
|---|---|
| `uv run pytest tests/test_compatible_chat.py -q` | 64 passed (62 from the guide + 2 added at review) |
| `uv run ruff format --check .` | 377 files already formatted |
| `uv run ruff check .` | All checks passed |
| `uv run pyright` | 0 errors |
| `make docs-check` | exit 0 |
| `make test-unit` | 3815 passed |
| `make test-integration` | 952 passed (Postgres, Keycloak, Redis up) |
| `git diff --cached --check` | clean |
| `uv run pre-commit run` | every hook passed on the staged files (exit 0) |

## Review

At completion two independent reviewers checked the staged change against
`143d08b`, one for repository standards and one for the task and lesson.
Neither found a blocking issue. Both noted that the chat route had no test
for a client leaving while the answer was produced; that test was added, as
was one accepting a chat at every upper bound (100 messages, an earlier
message of exactly 16,000 characters). The reviewer's question whether the
"no body byte read before the role check" covers the new route was checked:
`test_the_role_is_checked_before_the_body_is_read` is parametrized over every
POST route and passes for it.

## Known limits

- A follow-up is answered as a standalone Question: the native workflow has
  no History input yet, and client-written history cannot be trusted.
- No citations in the completion (M09-T07); `stream: true` refused (M09-T06).
- `_ERROR_TYPES` has no 422 entry: a VALIDATION failure raised before the
  stream would be labelled `type: "server_error"` with status 422. The SDK
  chooses its exception by status, so only the label is wrong. Not tested.
- `answer_failure_refusal`'s fallback for an unknown error code is untested.
- `response_model=ChatCompletion` is documentation only; the route returns a
  hand-built `JSONResponse` to add `X-Request-ID`.
- The native `POST /v1/questions` still answers 500 to an invisible question
  and to a client leaving mid-body.
- No production entry point builds the app yet, so the route runs only in
  tests until a composition root wires `AnswerStreamer`.

## What would falsify the design

Client-written text reaching the search or the model; an unsupported
parameter or role answered 200; a 200 carrying part of a failed Answer; the
body read for a caller without the `user` role; a refusal under
`/openai/v1` in the native shape or quoting a value.

## Reflection

Drafted by Claude at the learner's request; the learner should rewrite it in
their own words.

The protocol is stateless, so Open WebUI sends the whole chat every time, but
in OpenAI's protocol the client writes every message, the "assistant" ones
too. Treating them as the service's own past answers would let anyone place
unchecked text in front of the model, so the adapter answers only the newest
user message, and a real conversation thread has to come from the server's
stored Conversation, not from the request body. Because nothing is sent until
the native stream ends, a late failure can still be a proper HTTP error,
which the native SSE route, having already sent 200, cannot do.
