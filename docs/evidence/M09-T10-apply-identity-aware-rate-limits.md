# M09-T10 — Apply identity-aware rate limits evidence

Completed: 2026-12-02.

## Invariant

Every served route that changes something or spends money admits a request
only while the verified User has room in their allowance for that route's
Operation. The allowance is keyed only by the Operation and the User ID
derived from the token's issuer and subject; nothing else in the request
can choose or share it. It is checked after the token and the role and
before any ID or body is read. A refused request stores nothing and answers
429 `rate_limited` with `Retry-After` rounded up to whole seconds. When the
limit cannot be checked, the request is refused with 503
`dependency_unavailable`, never run unlimited. Reading routes (`GET`) are
not limited.

## Owners

- The arithmetic: `decide` in `rate_limits.py` (GCRA, one stored "full
  again at" time per key), and `_DECIDE`, the same steps in Lua, run by Redis
  as one step.
- The decision at the boundary: `permit` and `over_limit` inside
  `create_app`; `compatible_caller(..., limited=True)` for chat completions.
- Failure handling: `RedisRateLimiter.check` and `checked_reply` turn every
  client error or impossible reply into `RateLimitsUnavailable`; the app
  turns that into 503.
- Production wiring: `create_service` refuses to start without
  `KNOWLEDGE_SERVICE_REDIS_URL` and always passes a `RedisRateLimiter` whose
  client gives up after 0.5 s.
- Retries: the client, guided by `Retry-After`. The service retries nothing
  and refunds nothing.
- Durable truth: none. A rate key is a cost hint that expires when the
  allowance is full again (ADR 0011); losing Redis loses only allowances.

## Expected failure

Without the limit, one User with a valid token can loop `POST
/v1/questions` and pay for embeddings and model calls without bound. Keyed
by IP, every Open WebUI user would share one allowance; keyed by a header,
alice could spend bob's allowance or never be limited. Deciding in Python
with `GET` then `SET`, two API processes could both take the last request.
Failing open, a Redis outage would remove the limit exactly when nobody can
see it.

## What changed

| File | Change |
|---|---|
| `src/knowledge_service/rate_limits.py` | New: `RateLimit`, `LIMITS` (one per Operation), `decide`, `_DECIDE` (Lua), `RateLimiter`, `rate_key`, `RedisRateLimiter`, `checked_reply`, `RateLimitsUnavailable`, `CLOCK_SKEW_MS`, `wall_clock` |
| `src/knowledge_service/app.py` | `rate_limiter=` parameter; `permit`, `over_limit`, `_RateLimited` and its handler, `rate_limited_refusal`; `admit` and eight write routes call `permit`; chat completions limited through `compatible_caller(limited=True)`; 429 documented on the limited routes |
| `src/knowledge_service/service.py` | Requires `KNOWLEDGE_SERVICE_REDIS_URL`; `lease_client` with 0.5 s timeouts; `RedisRateLimiter`; closes the client on shutdown |
| `Makefile` | `make api` passes the local Redis URL; help says it needs `redis-up` |
| `tests/test_rate_limits.py` | New: 40 tests of the arithmetic, keys, bounds, and replies |
| `tests/test_rate_limits_integration.py` | New: 7 tests against real Redis |
| `tests/test_app_rate_limits.py` | New: 33 HTTP tests with a clock-controlled limiter |
| `tests/test_api_routes.py` | `ROUTE_ERRORS` lists 429 on the limited routes |
| `tests/test_service.py` | Redis URL in the settings; refuses to start without Redis; passes a `RedisRateLimiter` |
| `tests/test_service_integration.py` | Test Redis fixture that clears old rate keys; a real Keycloak user gets 429 from real Redis |
| `docs/threat-model.md`, `docs/architecture.md`, `docs/operations.md`, `README.md` | The Question-flood and no-identity rows, the known gaps, the `rate_limits` paragraph, the `make redis-up` step |

## Limits

| Operation (role) | Limited routes | Limit |
|---|---|---|
| `ask_questions` (user) | `POST /v1/questions`, `POST /openai/v1/chat/completions` | 5 at once, then 1 every 6 s |
| `manage_own_conversations` (user) | delete a Conversation, rate or unrate an Answer | 30 at once, then 1 every second |
| `configure_sources` (content-manager) | register, change, enable, disable a Source | 10 at once, then 1 every 6 s |
| `start_synchronization_runs` (content-manager) | start a synchronization | 3 at once, then 1 every 20 s |
| `recover_jobs` (administrator) | retry or cancel a Job | 10 at once, then 1 every 6 s |
| `run_paid_evaluation` (evaluator) | none served yet | 1 at once, then 1 every 10 minutes |
| the other three | none served yet | 10 at once, then 1 every 6 s |

Agent workflows have no route yet (M11). They are covered in advance:
`test_every_operation_has_a_limit` fails for an Operation without a limit,
and `test_every_route_that_changes_or_spends_is_limited` walks every served
non-`GET` route in `api_routes.ROUTES` and fails unless it answers 429 for
its own Operation.

## Behaviour proved

| Case | Result |
|---|---|
| 5 Questions at once, then a sixth | five pass the limit; the sixth 429, `Retry-After: 6` |
| One interval later | one more passes, the next is 429 |
| Hammering while refused | the wait does not grow: a refusal stores nothing |
| An hour of quiet | refills one burst, not more |
| A wait of 1.001 s or 5.001 s | `Retry-After` 2 or 6, never rounded down, never 0 |
| A refused 100 KB malformed body | 429, the body never parsed |
| erin (user and content-manager) uses up Questions | her Source change still passes the limit |
| A content manager asks; no token; a forged token | 403, 401, 401; the limiter never asked |
| `X-User-ID`, `X-Forwarded-For`, `X-Real-IP`, `Forwarded`, `?user_id=` naming bob | still alice's allowance; only alice's and bob's real IDs ever reach the limiter |
| A second token for alice with other groups | shares her allowance: 429 |
| Every served `GET` and listing models | never asks the limiter |
| Limiter down | 503 `dependency_unavailable`, `Retry-After: 5`, the store untouched; the same in OpenAI's shape |
| Redis: 20 random scenarios of 60 steps, with clocks going back | `_DECIDE` decides exactly as `decide` every time |
| Redis: 50 requests at once | exactly 5 allowed |
| Redis: a planted value with no expiry, far in the future | read as full, overwritten with an expiry; no lockout |
| Redis: a value that is not a number | read as full |
| Redis: key lifetime | expires when the allowance is full again |
| Redis down (closed port) | `RateLimitsUnavailable` |
| Real Keycloak alice, 31 Conversation deletes, real Redis | `[204] * 30 + [429]` |
| `create_service` without a Redis URL | refuses to start |

## Deliberate breaks

Each break applied in turn with `PYTHONDONTWRITEBYTECODE=1`, the three new
test files run against real Redis, then restored:

| Break | Caught by |
|---|---|
| `decide`: `if full_at_ms is None:` | `test_a_stored_time_beyond_a_full_burst_is_read_as_full` (1 failed) |
| `_DECIDE`: drop the far-future clause | `test_a_planted_far_future_value_never_locks_a_user_out` (1) |
| `_DECIDE`: drop `+ skew` | `test_redis_decides_exactly_as_the_python_steps` (1) |
| `check` returns the raw reply | the reply tests (21) |
| `check` catches only `(redis.RedisError, OSError)` | the `ValueError` case (1) |
| `int(...)` instead of `math.ceil(...)` | `test_retry_after_rounds_up_to_whole_seconds` (2) |
| Questions `RateLimit(6, ...)` | `test_the_documented_limits_hold` (1) |
| `admit` reads the Question before `permit` | `test_a_refused_body_is_never_read` and the `/v1/questions` route case (2) |

All eight were caught.

## Gates

| Command | Result |
|---|---|
| `pytest -q tests/test_rate_limits.py` | 40 passed |
| `pytest -q tests/test_app_rate_limits.py` | 33 passed |
| `pytest -q tests/test_api_routes.py tests/test_app_rate_limits.py tests/test_rate_limits.py` | 130 passed |
| `pytest -q tests/test_service.py` | 9 passed |
| `KNOWLEDGE_SERVICE_TEST_REDIS_URL=redis://127.0.0.1:6380/15 pytest -q -m integration tests/test_rate_limits_integration.py` | 7 passed |
| `pytest -q -m integration tests/test_service_integration.py` (PostgreSQL, Redis, Keycloak) | 6 passed |
| `make format`, `make lint`, `make typecheck` | no changes, all checks passed, 0 pyright errors |
| `make test-unit` | 4056 passed |
| `make test-integration` (PostgreSQL, Redis, Keycloak running) | 991 passed |
| `make docs-check` | passed |
| `git diff --check` | passed |

## Completion review

Two independent reviewers ran on the finished worktree, one per axis.

- **Spec:** no blocking gap. The four new files match the lesson's code
  byte for byte (`diff` of the extracted blocks was empty); `app.py` matches
  Steps 5a-5g; all 10 served non-`GET` routes reach `permit` before any ID
  or body, every remaining `authenticate` plus `require` pair is a `GET`;
  service, Makefile, tests, and docs match Steps 6, 8, and 9.
- **Standards:** no blocking violation. Logs carry only the Operation; the
  Redis URL stays a `SecretStr` until the client is built; the key holds
  only `Operation.value` and the derived UUID; keys expire (ADR 0011); the
  module sits beside `leases` (ADR 0013) in its style; clients are closed.

Non-blocking observations, left as they are:

1. The limiter's client comes from `leases.lease_client`, which is really a
   general bounded Redis client factory; a neutral name would read better.
2. The comment on `Settings.redis_url` still describes only the worker
   broker, though the API now requires it for rate limits.
3. There are now two 429 codes: `rate_limited` (per User, built by hand like
   `FORBIDDEN`) and `capacity_exceeded` (`FailureKind.CAPACITY`, with the
   `throttled` telemetry outcome). A per-User refusal gets no `throttled`
   outcome.
4. The service integration fixture deletes every rate key in the test Redis;
   safe for the repository's one-run-at-a-time integration runs, not for two
   concurrent runs.
5. `RateLimit` raises a plain `ValueError`, where `leases` uses a named
   subclass.

## Security and privacy

The Redis key holds only the Operation and the derived User ID (a UUID),
never a token, a name, an email address, or a claim. Log lines name only
the Operation and the outcome, as `docs/security.md` requires. The Redis URL
stays a `SecretStr` until the client is built. No paid or external call is
made by the limiter or its tests: cost is zero. Each limited request adds
one bounded Redis round trip (at most 0.5 s to connect and to reply).

## Replay and cancellation

An allowance is used when the request is admitted. A request cancelled or
failing after that (a 404, a model outage) still counts; a replayed request
counts again. Nothing is refunded, so broken requests cannot run unlimited.
A request refused by the limit did no work, so it is safe to replay after
`Retry-After`.

## Known limits

- The limit counts requests, not model tokens or money; a daily token or
  cost budget per User is still to come.
- Requests that fail authentication are not limited.
- A Redis outage refuses every limited route with 503; `/health/ready`
  checks only the database.
- API clocks that differ shift the limit slightly; a clock that jumps back
  more than a burst plus one minute gives its User one fresh burst.

## What would falsify the design

- Normal Open WebUI users seeing 429 on `ask_questions`: a rising count of
  `request rate limited: ask_questions` lines while traffic per User looks
  human would say the burst of 5 or the 6 s interval is too tight. The
  first change would be the numbers in `LIMITS`, not the algorithm.
- Redis outages long or frequent enough that the 503s cost more than an
  unlimited minute would: then a bounded local fallback limiter is worth
  more than failing closed.
- `test_many_requests_at_once_take_exactly_one_burst` letting more than 5
  through would show the decision is not atomic.
- A real bill dominated by a few long Questions under the request limit
  would show request counts are the wrong unit, and call for a token
  budget.

## Reflection (draft for the learner to rewrite)

1. Full-at is 10:00:30, so the next request is allowed from 10:00:06, and a
   script that waits exactly 6 s arrives at the allowed moment; `decide`
   compares with `<`, so it runs. Rounding 5.001 s down to 5 would bring the
   client back 1 ms early, to be refused again with `Retry-After: 1`.
2. A script whose broken requests never count is worse: it runs unbounded
   and can probe or spam audit rows. A User losing a request or two to an
   outage is bounded by one interval each and refills on its own.
3. Fail open fits a limit that protects nothing costly, such as a cheap
   read whose abuse the database already bounds, or when the outage cost
   (blocked users) is known to exceed the worst unlimited spend during it,
   for example with a hard per-account spending cap at the model provider.
4. 300 ms ahead with a 6 s interval is about 0.05 of a request, so
   effectively none. `CLOCK_SKEW_MS` only decides when a stored time is too
   far ahead to be believed; values inside it make the request wait, and
   values beyond it give at most one burst, which is what a new User gets.
5. See "What would falsify the design": 429 counts per Operation from the
   log lines, compared with active Users, and complaints from Open WebUI
   users; the first change would be the `ask_questions` numbers.
6. `test_every_route_that_changes_or_spends_is_limited`: it is built from
   `api_routes.ROUTES`, so a new served write route is tested the moment it
   is listed, without anyone remembering to add a test.

Claude implemented all steps at the learner's request and drafted the
evidence and reflection, which the learner should rewrite in their own
words.
