# M09-T11 — Publish interface contract documentation evidence

Completed: 2026-12-02.

## Invariant

The native API's contract is a committed, reviewed file that is exactly
what the app serves: `docs/api/openapi.json`, version `1.0.0` (its major
number the one in `/v1`), with the bearer scheme, the row's summary, and
the permitted roles on every served `/v1` route, and nothing about one
machine. A change to a route, a field, or an error fails a test until
`make openapi` rewrites the file, so the change shows as a diff in review.
The API guide, `docs/api/README.md`, lists every served route once with
its roles, and its example requests, streams, and error body are checked
against the real routes, the real stream reader, and the real refusal.

## Owners

- The document's additions: `api_routes.documented`, from the route table
  and `roles.PERMISSIONS`; it refuses a served route no role permits.
- Serving it: `contract` inside `create_app`, which replaces `app.openapi`
  and caches the document per app. Request handling is unchanged; token
  and role checks stay inside the handlers (M07 order).
- The file: `api_contract.openapi_text` (sorted keys, two-space indent),
  written by `scripts/export_openapi.py` through `make openapi`.
- Drift: `tests/test_api_contract.py`.
- Tokens for examples: `scripts/local_token.py` through `make -s token
  WHO=...`, reusing `tests/keycloak_flow.py`.
- Retries: the client. The service has no `Idempotency-Key`; the guide's
  "Repeat" column says per route why a repeat is safe or not.

## Expected failure

Without this, the contract lived only in a running process's memory: a
route gaining 429 in M09-T10 was visible only as Python in review. The
served document said `0.1.0`, no route needed a token, and nothing told a
client how to get one, which requests are safe to repeat, or what an
Answer stream looks like. A guide without tests would rot silently: wrong
roles, a renamed route, or a changed stream event look exactly like
correct ones.

## What changed

| File | Change |
|---|---|
| `src/knowledge_service/api_routes.py` | `API_VERSION = "1.0.0"`, `BEARER`, `documented` |
| `src/knowledge_service/app.py` | `API_DESCRIPTION`; `FastAPI(version=..., description=...)`; `contract` replaces `app.openapi` |
| `src/knowledge_service/api_contract.py` | New: `OPENAPI_FILE`, `openapi_text` |
| `scripts/export_openapi.py` | New: writes `docs/api/openapi.json` |
| `scripts/local_token.py` | New: prints a local access token for alice, bob, or carol; errors on stderr, exit 2 for an unknown name |
| `Makefile` | `openapi` and `token` targets (`WHO`, not `USER` or `AS`) |
| `docs/api/openapi.json` | New, generated: 2,608 lines |
| `docs/api/README.md` | New: the API guide, with a real captured Answer stream |
| `tests/test_api_contract.py` | New: 16 tests |
| `README.md` | Navigation link to the guide; `make openapi` and `make token` |
| `docs/architecture.md` | The paging sentence corrected (newest first: an item added while paging shows on the next pass); a paragraph on `documented`, `API_VERSION`, the committed file, and the guide |

## Behaviour proved

Live, against `make api` on the demo database with the local Keycloak and
Redis, using only commands from the guide:

| Request | Result |
|---|---|
| `/openapi.json` | version `1.0.0`; `POST /v1/sources` has `[{"bearer": []}]` and "Register a Source" |
| `GET /health/ready` | 200 `{"status":"ready"}` |
| `GET /v1/sources` without a token | 401 `unauthenticated`, the body the guide shows |
| `make -s token WHO=bob` | a 1,255-character token, nothing else on stdout |
| `make -s token WHO=mallory` | `usage: local_token.py alice|bob|carol`, exit 2 |
| `GET /v1/sources?limit=1`, then its `next_cursor` | 200, 200 |
| `GET /v1/sources?Limit=1` | 422 `validation_error` |
| `POST /v1/questions` as alice (one paid Question) | 200, a complete stream: metadata, 8 text pieces, checking, citation, usage (522 + 39 = 561 tokens), completion `answer`; pasted into the guide |
| `GET /openai/v1/models` | 200, `knowledge-base` |
| Chat completion with `"temperature":0.2` | 400 `unsupported_parameter`, `param` `temperature`, no model call |
| `POST /v1/sources` (bob), then the same body again | 201, then 409 `source_exists` |
| `PATCH` the Source, its synchronization history, `disable` | 200, 200, 200 (the demo Source is left disabled) |
| `GET /v1/job-decisions` as carol | 200 |

The synchronization start was not run, so no Job was left queued against
the made-up `/srv/handbook` folder.

## Deliberate breaks

Each applied in turn with `PYTHONDONTWRITEBYTECODE=1`, the contract tests
run, then restored byte for byte:

| Break | Caught by |
|---|---|
| Summary "Register a Source" to "Register a new Source" | `test_the_committed_openapi_file_is_what_the_app_produces`, `test_every_native_route_declares_the_bearer_scheme` |
| Guide: `/v1/job-decisions` roles to `content-manager` | `test_the_guide_lists_each_served_route_once_with_its_roles` |
| Guide: `"$API/v1/job-decisions"` to `"$API/v1/sources/enable"` | `test_every_example_request_names_a_route_and_a_method_it_allows` |
| Error stream: `"retry":"caller"` to `"retry":"service"` | `test_the_example_error_stream_is_a_version_2_retry_by_the_caller` |
| `openapi.json` with Windows line endings | `test_the_committed_openapi_file_is_what_the_app_produces` |

All five were caught. (A first attempt at the fourth changed the prose
mention of `"retry":"caller"` in the client rules instead of the example,
and nothing failed, as it should: the test checks the example only.)

## Gates

| Command | Result |
|---|---|
| `pytest -q tests/test_api_contract.py` | 16 passed |
| `make format-check` | 399 files already formatted |
| `make lint` | all checks passed |
| `make typecheck` | 0 errors |
| `make test-unit` | 4072 passed |
| `make test-integration` (PostgreSQL, Redis, Keycloak running) | 991 passed |
| `make docs-check` | passed |
| `make openapi` twice | no change to the committed file |
| `git diff --check` | passed |
| `pre-commit run --files` on every changed file | all hooks passed, including gitleaks |

## Completion review

Two independent reviewers ran on the finished worktree, one per axis.

- **Spec:** no gap in the code or the docs. Every lesson code block matches
  its file, extracted and diffed; the guide matches Step 6 byte for byte
  except the real answer stream, which is complete and consistent;
  `openapi.json` is byte-identical to `openapi_text()`; every guide claim
  checked (30 error codes, rate limits, page limits, body caps, the
  4,000-character limit, the model name, the error-stream retry mapping)
  holds in the code.
- **Standards:** no blocking violation. No host, token, path, or secret in
  `openapi.json`; the token script writes only the token to stdout and no
  secret to stderr; no import cycle; the file has the same hash under three
  hash seeds.

Non-blocking observations, left as they are:

1. `make token WHO=...` pastes `WHO` into single quotes, so a value with a
   `'` breaks out of them before the script's allow-list runs. The only
   person at risk is the one typing the command; passing it through the
   environment (`"$$WHO"`) would close it.
2. `scripts/local_token.py` imports a test helper through `sys.path`, the
   only script to do so.
3. `COMMITTED` is read at import, so a missing or broken `openapi.json`
   is a collection error rather than the test's "run `make openapi`" hint.
4. `test_the_openapi_text_is_the_same_on_every_run` compares two calls in
   one process; the comparison with the committed file is the real guard
   against hash-seed dependence.
5. The paging-sentence correction in `docs/architecture.md` is a behaviour
   claim fix unrelated to OpenAPI; worth naming in the commit message.

## Security and privacy

The committed file has no `servers` entry, no `localhost` or `127.0.0.1`,
no `/openai/v1` route, and no token; a test checks each. The token script
reads passwords from the Git-ignored `deploy/keycloak/.env`, prints only
the access token, and never prints a password or the client secret. Tokens
last five minutes. Cost: one paid Question for the captured stream (561
model tokens, well under one cent); the refused chat completion made no
model call; the tests make no network or paid call.

## Replay and cancellation

The guide states it per route: a repeated Question is a second paid
Answer; a repeated synchronization start returns the open Job; a repeated
Source registration answers 409 `source_exists`; the same rating twice
changes nothing; a repeated Job retry is not safe once the Job has failed
again, so an administrator checks `GET /v1/job-decisions` first. Closing
the connection cancels an Answer; streams cannot be resumed and
`Last-Event-ID` is ignored.

## Known limits

- No served route returns Conversation or Message IDs yet, so the delete
  and rating routes cannot be reached from the guide alone.
- No `Idempotency-Key`: a Question repeated after a timeout is paid twice.
- `scripts/` is outside Pyright's `include`; Ruff still checks it.
- The minor-version rule (raise it for an addition) is a review rule; the
  test checks only that the major number matches `/v1`.
- SSE event shapes are described in the guide, not in `openapi.json`.

## What would falsify the design

- `openapi.json` diffs dominated by changes no client cares about (FastAPI
  or Pydantic upgrades reordering or renaming schema details) would make
  the file noise in review; then a normalised or route-level comparison
  would serve better than whole-file bytes.
- A consumer failing to call an example from the guide alone, while the
  tests pass, would show the tests check form, not usability.
- Clients generated from the file still sending no token would show the
  security scheme is not where their generator reads it.

## Reflection (draft for the learner to rewrite)

1. Show the error's `message` in place of the partial text: the guide's
   rule "replace the text on an error". The HTTP status was already sent
   as 200 with the first byte of the stream, so a late failure can only be
   an event.
2. The first call answers 202 with a queued Job (or 200 with an open one).
   After the Source is disabled, the second call answers 409
   `source_disabled` (or 200 with the Job already open, if that check comes
   first). The script learns the Source's state changed, and should read
   the Source before deciding.
3. M09-T10 added 429 responses to eight routes, each of which already had a
   200; "every route has a 200" would still pass, while the whole-file
   comparison failed until `make openapi` showed the new 429s.
4. "Safe: the second call answers 409 `source_exists` and creates
   nothing": a test would register the same Source twice and assert one
   201, one 409, and one row.
5. If most `openapi.json` diffs came from dependency upgrades rather than
   contract changes, reviewers would stop reading them, and the file would
   no longer do its job.

Claude implemented all steps at the learner's request, ran the guide's
examples and the deliberate breaks, and drafted the evidence and
reflection, which the learner should rewrite in their own words.
