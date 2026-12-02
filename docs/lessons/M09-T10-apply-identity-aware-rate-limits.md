# M09-T10 — Apply identity-aware rate limits

Task: [M09-T10 — Apply identity-aware rate limits](../curriculum/milestones/M09-product-interfaces/M09-T10-apply-identity-aware-rate-limits.md)

## What you will do

This lesson puts a speed limit on the requests that cost money or change something. Today one User with a valid token can send Questions as fast as their script can loop, and each Question pays for embeddings and one or two model calls. After this lesson, each User gets their own allowance for each operation, kept in Redis, and a request over the allowance is refused before it does any work.

A concrete example. alice uses a script that sends six Questions at 10:00:00:

```text
POST /v1/questions  x5 at 10:00:00   -> each one runs (200, an Answer streams)
POST /v1/questions  #6 at 10:00:00   -> 429 rate_limited, Retry-After: 6
                                        no body read, no model call
POST /v1/questions  at 10:00:06      -> runs: one more Question every 6 seconds
POST /v1/questions  as bob at 10:00:00 -> runs: bob has his own allowance
POST /v1/questions  as alice with "X-User-ID: <bob>" -> still alice's allowance: 429
Redis is down       -> 503 dependency_unavailable, Retry-After: 5; nothing runs
```

This lesson includes coding. Steps 2 to 8 change code or tests. Step 1 is reading, Step 9 is documentation, and Step 10 is running checks.

| What the task asks | Where it is done |
|---|---|
| Rate-limit Questions | Blocks 1 and 5; Steps 2 and 5 (`/v1/questions` and the chat completions adapter) |
| Rate-limit expensive administration | Block 5; Step 5 (Sources, synchronizations, Job retry and cancel) |
| Rate-limit agent workflows | Block 5: no agent exists yet; every Operation already has a limit, and a test fails for any new write route that skips the check |
| By verified identity and operation | Block 2; Steps 2 and 7 |
| Safe Redis failure behaviour | Block 4; Steps 2, 5, and 8 |
| Clock-controlled tests: bursts, recovery, role-specific limits, no identity spoofing | Block 6; Steps 3, 4, and 7 |
| Real infrastructure where its behaviour is under test | Steps 4 and 8 (Redis, and Keycloak with Redis) |
| Explain what would falsify the design | Reflection questions |

Terms you need:

- **Rate limit**: a rule for how many requests one caller may make in a stretch of time, like a turnstile that lets a few people through at once and then one every few seconds.
- **Allowance**: what one User has left for one operation right now. Spending a request uses one; time refills it.
- **Burst**: how many requests the allowance holds when full, so how many may run at once after a quiet period. For Questions it is 5.
- **Interval**: how long it takes to refill one request. For Questions it is 6 seconds.
- **GCRA** (generic cell rate algorithm): the way this lesson tracks an allowance with one stored number per User and operation: the moment the allowance will be full again.
- **Lua script**: a small program that Redis runs inside itself as one step. Nothing else touches Redis while it runs. The leases from M08 already use two.
- **Fail closed**: when the limit cannot be checked, refuse the request. The opposite, **fail open**, lets it through unchecked.

## Before you begin

These blocks explain each choice the code depends on: what goes wrong without it, and why the fix works. Read them before the steps. Each step points back to its block.

### 1. One stored number per allowance: "full again at"

The service needs to know, for alice and Questions, whether she may ask one more right now. Storing a list of her recent request times would grow with every request. GCRA stores one number instead: the moment her allowance will be full again. We call it **full-at**.

Each allowed request pushes full-at one interval (6 seconds) later. A request is refused when full-at would end up more than a full burst (5 × 6 = 30 seconds) ahead of now. Here is alice's script at 10:00:00, then two more tries:

| Time | Request | Stored full-at before | Full-at if allowed | Allowed if now ≥ that minus 30 s | Result | Stored after |
|---|---|---|---|---|---|---|
| 10:00:00 | 1 | none (read as now) | 10:00:06 | 09:59:36 | runs | 10:00:06 |
| 10:00:00 | 2 | 10:00:06 | 10:00:12 | 09:59:42 | runs | 10:00:12 |
| 10:00:00 | 3 | 10:00:12 | 10:00:18 | 09:59:48 | runs | 10:00:18 |
| 10:00:00 | 4 | 10:00:18 | 10:00:24 | 09:59:54 | runs | 10:00:24 |
| 10:00:00 | 5 | 10:00:24 | 10:00:30 | 10:00:00 | runs | 10:00:30 |
| 10:00:00 | 6 | 10:00:30 | 10:00:36 | 10:00:06 | 429, wait 6 s | 10:00:30 (unchanged) |
| 10:00:06 | 7 | 10:00:30 | 10:00:36 | 10:00:06 | runs | 10:00:36 |
| 10:00:07 | 8 | 10:00:36 | 10:00:42 | 10:00:12 | 429, wait 5 s | 10:00:36 (unchanged) |

The hidden basic fact: **a refused request stores nothing.** If refusals also pushed full-at later, a script that keeps hammering would lock its own User out forever. The wait in the 429 is exactly "allowed from" minus now, so `Retry-After` tells the client when to come back. It is rounded up to whole seconds and is never 0.

Two more rules come from this one number. A stored full-at in the past means "full now", so a long quiet period refills only one burst, never more. And Redis can delete the key at the moment full-at passes, because by then the key would say "full" anyway. So an idle User leaves nothing behind.

In code, this is the function `decide` in `rate_limits.py`. It takes the stored value, the current time in milliseconds, and the limit, and returns the decision and the value to store.

An everyday picture: a parking meter that shows "paid until". Each coin moves "paid until" forward by a fixed time, and the meter refuses coins once "paid until" is more than 30 minutes ahead.

### 2. The allowance belongs to the verified User, never to anything the request says

The concrete situation: Open WebUI runs in one container, so every user's chat reaches the API from the same IP address. A limit keyed by IP would put alice, bob, and carol in one shared allowance, so one busy user would block everyone else. A limit keyed by a header such as `X-User-ID` or `X-Forwarded-For` is worse: alice writes bob's ID in the header and uses up bob's allowance, or sends a new made-up value each time and is never limited.

What we do: the Redis key is built only from the operation and the User ID the token proves. That User ID is the one the whole service already uses: `user_id_for(issuer, sub)`, a UUID derived from the issuer and the token's subject.

```text
knowledge-service.v1:rate:ask_questions:3f6c...-....-....-....-............
                          ^ operation    ^ verified User ID (from iss + sub)
```

The hidden basic fact: **two tokens for the same person share one allowance.** A new login gives alice a new token string, possibly with other groups, but the same issuer and subject. So the same User ID and the same key. Logging in again does not reset anything. `rate_key` also refuses a plain string where an `Operation` or `UserId` belongs, so a claim read straight from a token can never become a key by accident.

Today's harm without this: the threat model lists "A Question floods the model to run up cost" with no control but per-stream budgets. Each single stream is bounded, but the number of streams is not.

### 3. The decision happens inside Redis in one step

The concrete situation: in production two API processes run behind a load balancer. alice has used 4 of her 5 Questions. Her script sends requests 5 and 6 at the same moment, and they reach different processes. Suppose each process read the value, decided in Python, and wrote back:

| Moment | API process A | API process B | Redis holds |
|---|---|---|---|
| t1 | `GET` full-at: 10:00:24 | | 10:00:24 |
| t2 | | `GET` full-at: 10:00:24 | 10:00:24 |
| t3 | decides "allowed", `SET` 10:00:30 | | 10:00:30 |
| t4 | | decides "allowed", `SET` 10:00:30 | 10:00:30 |

Both requests ran, so alice got 6 Questions in a burst of 5. Redis counted only one of them. With 50 requests at once, many more slip through the same way.

The hidden basic fact: **Redis runs one script at a time, start to finish.** A Lua script that reads, decides, and writes is one step, so nothing can run between its `GET` and its `SET`. This is the same trick `leases.py` uses to renew a lease only if it still holds the right token.

The fix, was and became:

```text
was (two round trips):   GET key  ->  decide in Python  ->  SET key
became (one step):       EVAL _DECIDE 1 key now interval burst skew
                         inside Redis: GET, compare, SET ... PX ...
```

`_DECIDE` is `decide` written again in Lua. Two copies of one rule can drift apart, so an integration test feeds the same random sequence of times to both and requires the same answer every time. Another test fires 50 requests at once and requires exactly 5 to pass.

An everyday picture: a single ticket clerk who checks the remaining seats and hands you a ticket before turning to the next person, instead of two clerks reading the same seating chart.

### 4. When Redis does not answer, refuse the request

The concrete situation: Redis restarts for 20 seconds while alice's script is running. The limiter cannot read her allowance. There are two choices:

| Choice | What alice's script gets during the outage | What it costs |
|---|---|---|
| Fail open (let it through) | Every Question runs, unlimited | Each one pays the model; the limit vanishes exactly when nobody can see it |
| Fail closed (refuse) | 503 `dependency_unavailable`, `Retry-After: 5` | Limited routes stop for 20 seconds, for everyone |

We fail closed. The task asks for "safe" failure, and the threat this lesson answers is spending money. Reading routes (`GET`) never ask Redis, so they keep working.

The hidden basic fact: **a Redis client with no timeout can wait for ever.** A plain redis-py client waits as long as the operating system allows when Redis is up but stuck. `lease_client` from M08 already makes "one attempt with a time limit" clients. The service builds one with half a second for connecting and for each reply. So a stuck Redis costs each limited request at most about half a second before the 503.

Every way Redis can fail becomes one typed error, `RateLimitsUnavailable`:

| Failure | What redis-py raises | Becomes |
|---|---|---|
| Nothing listens on the port | `ConnectionError` | `RateLimitsUnavailable`, then 503 |
| Redis answers too slowly | `TimeoutError` | `RateLimitsUnavailable`, then 503 |
| The connection breaks mid-reply | `OSError` | `RateLimitsUnavailable`, then 503 |
| Something on the port answers with garbage | `ValueError` while parsing | `RateLimitsUnavailable`, then 503 |
| A reply `_DECIDE` could not give (wrong shape, wait too long) | nothing: our own check | `RateLimitsUnavailable`, then 503 |

The last two rows come from the adversarial review of the prototype. Before the fix, a garbage reply gave a plain 500 instead of a 503.

### 5. Which requests count, and in which order the checks run

**Which requests count.** Every served route that changes something or spends money, which in this API is every route that is not a `GET`:

| Operation (role) | Limited routes | Limit |
|---|---|---|
| `ask_questions` (user) | `POST /v1/questions`, `POST /openai/v1/chat/completions` | 5 at once, then 1 every 6 s |
| `manage_own_conversations` (user) | delete a Conversation, rate or unrate an Answer | 30 at once, then 1 every second |
| `configure_sources` (content-manager) | register, change, enable, disable a Source | 10 at once, then 1 every 6 s |
| `start_synchronization_runs` (content-manager) | start a synchronization | 3 at once, then 1 every 20 s |
| `recover_jobs` (administrator) | retry or cancel a Job | 10 at once, then 1 every 6 s |
| `run_paid_evaluation` (evaluator) | none served yet (M10-T11) | 1 at once, then 1 every 10 minutes |
| the other three | none served yet | 10 at once, then 1 every 6 s |

Reading routes are not limited. `GET /v1/jobs/{job_id}` is what a content manager polls while a synchronization runs. If polling shared the `start_synchronization_runs` allowance, watching a sync would stop you from starting the next one. Reads are bounded by page sizes and cost no model calls.

These are **role-specific limits**: each Operation belongs to exactly one role, so each limit is that role's. A person with two roles has two separate allowances. Using up Questions does not touch their Source changes.

**Agent workflows.** No agent or agent route exists yet: they arrive in M11. Two things make sure they are limited the day they arrive. `LIMITS` must have an entry for every `Operation`, and a test fails when one is missing. Another test walks every served non-`GET` route in `api_routes.ROUTES` and fails unless that route answers 429 when the limiter says no.

**The order of the checks:**

```text
token -> role -> allowance -> ID and body -> the work
 401      403      429          422/413/404    200/204/...
```

Each position has a reason:

- **After the token**, because the key needs a verified User ID. A request without a token has nobody to charge.
- **After the role**, so a caller without the role uses no allowance and never reaches Redis. A content manager who calls `/v1/questions` by mistake gets 403 every time, not a 429 after five.
- **Before the ID and the body**, so a refused caller costs nothing: no 64 KiB body is parsed, no database row is read, no audit row is written. This closes the M09-T09 known limit: each refused rating wrote one `denied` audit row, "with no limit until M09-T10". Now at most 30 at once and one a second per User.

The hidden basic fact: **an allowance is used when the request is admitted, not when it succeeds.** A Question that then fails with a model outage, or a rating that answers 404, still counts. Refunding failures would let a script that sends broken requests run unlimited.

In code, one helper does the three checks: `permit(request, operation)` inside `create_app`. Every limited native route calls it instead of `authenticate` plus `require`. The OpenAI-compatible adapter answers in OpenAI's error shape, so it does the same checks through `compatible_caller(request, limited=True)`, which returns a refusal instead of raising one.

### 6. The clock comes from the API, so tests can move it

The concrete situation: the task asks for "clock-controlled tests". A test that really waits 6 seconds for a refill is slow and flaky. So the limiter does not read the time itself. It takes a `clock`, a function that returns milliseconds since 1970. Production passes `wall_clock`. Tests pass an object whose `now` they move by hand.

The Lua script therefore gets `now` as an argument instead of asking Redis for its own time. Every API process reads its own wall clock, and those clocks can differ by a few milliseconds. The rule this creates:

- A clock d seconds ahead lets about d ÷ interval extra requests through. With synchronized servers d is milliseconds, so this is nothing.
- A clock that jumps back must not create a lockout or a free reset. A stored full-at at most a burst plus one minute ahead (`CLOCK_SKEW_MS`) is treated normally: the request waits. A stored full-at further ahead than that cannot come from any of our clocks. It means a clock jumped back far, or someone wrote the key by hand without an expiry. Such a value is read as "full", like a missing key, and overwritten with an expiry. Without this rule, one planted key with no expiry would lock its User out for good. The adversarial review found that.

An everyday picture: a stopwatch the referee holds, instead of each player reading their own watch. In tests the referee is the test.

### 7. Production must have limits; tests may leave them out

`create_app` gets a new parameter, `rate_limiter`. Over 50 existing tests call `create_app` for things that have nothing to do with limits. So `None` means "no limits" there, and those tests stay unchanged. Production never takes that path: `create_service`, the one place that builds the real app, refuses to start without `KNOWLEDGE_SERVICE_REDIS_URL` and always passes a `RedisRateLimiter`. A unit test checks exactly that. An integration test logs in as the real Keycloak user alice and gets a 429 from real Redis.

`make api` now passes the local Redis URL, so run `make redis-up` before it.

### Known limits

- The limit counts requests, not tokens or money. A daily token or cost budget per User is still to come.
- Requests that fail authentication are not limited. Each costs one token check, and the key refresh is already bounded to once per 30 seconds.
- A Redis outage stops every limited route with 503 until Redis answers, and `/health/ready` still checks only the database.
- The allowance is used on admission, so failed requests count (Block 5).
- Clock skew between API processes shifts the limit slightly (Block 6).

## Step 1 — Read and predict

**No coding in this step.** You read the code this lesson changes and write down three predictions. The predictions make the tests in later steps mean something to you.

Read these, in this order:

- `src/knowledge_service/leases.py`: `lease_client` (bounded Redis calls) and the two Lua scripts. Your limiter reuses both ideas.
- `src/knowledge_service/roles.py`: `Operation` and `PERMISSIONS`. Your limits are keyed by `Operation`.
- `src/knowledge_service/app.py`: `admit`, `authenticate`, `compatible_caller`, and the routes that call `require(caller.roles, ...)`. Note that the `GET` and non-`GET` routes look the same today.
- `src/knowledge_service/errors.py`: `FailureKind.DEPENDENCY` answers 503 with `Retry-After: 5`. That is what a Redis outage will answer.

Write down your answers before you go on:

1. With a burst of 5 and an interval of 6 seconds, alice sends 5 Questions at 10:00:00 and one at 10:00:04. What `Retry-After` does the sixth get? (Answer: 2. Full-at is 10:00:30, so allowed from 10:00:06.)
2. A content manager sends `POST /v1/questions` ten times. Which status do they get each time, and does Redis see any of them? (Answer: 403 every time; Redis sees none.)
3. Which existing test file will fail first when you add 429 to the routes' OpenAPI documentation? (Answer: `tests/test_api_routes.py`, its `ROUTE_ERRORS` table.)

**Check:** you can say, for each of the four files, which function you will touch or reuse.

## Step 2 — Write the rate limit module

**Coding step.** Create `src/knowledge_service/rate_limits.py`.

**In plain words:** this file is the rate limit itself. It lists how much room each operation gets and holds the one rule that decides "allowed now, or wait this long". It also holds the same rule written for Redis, and a small object that asks Redis and turns any failure or strange reply into one clear "unavailable" error.

| Part | What it holds or does |
|---|---|
| `CLOCK_SKEW_MS` | One minute: how far apart two API clocks may be (Block 6) |
| `Clock`, `wall_clock` | The clock as milliseconds since 1970; tests pass their own (Block 6) |
| `RateLimit` | A burst and an interval, checked to sane bounds |
| `LIMITS` | One `RateLimit` per `Operation`, read-only (Block 5) |
| `RateDecision`, `Step` | "Allowed", or "refused, retry after"; plus the value to store |
| `decide` | GCRA in Python (Block 1), with the far-future rule (Block 6) |
| `_DECIDE` | The same rule in Lua, run by Redis as one step (Block 3) |
| `RateLimitsUnavailable` | The one error for "no decision could be made" (Block 4) |
| `RateLimiter` | The interface `create_app` depends on: `check(operation, user_id)` |
| `rate_key` | The Redis key from an `Operation` and a `UserId` only (Block 2) |
| `RedisRateLimiter`, `checked_reply` | Runs `_DECIDE`; any failure or impossible reply becomes `RateLimitsUnavailable` |

The whole file:

```python
"""Rate limits: how often one User may run one costly operation.

Each User has one allowance per Operation, kept in Redis under a key built
only from the verified User ID and the Operation, so nothing a client sends
can choose or share another allowance. An allowance is a burst of requests
that refills at a steady pace: the generic cell rate algorithm (GCRA), which
stores one number per key, the time at which the allowance is full again.

A limit is a hint about cost, never business state (ADR 0011). When Redis
does not answer, the limiter raises `RateLimitsUnavailable` and the request
is refused: a Redis outage must not turn into unlimited paid work.
"""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from types import MappingProxyType
from typing import Final, Protocol, cast

import redis
import redis.asyncio

from knowledge_service.identifiers import UserId
from knowledge_service.roles import Operation

NAMESPACE: Final = "knowledge-service.v1:rate:"
# How far apart the clocks of two API processes may be. A stored time
# further ahead than a full burst plus this cannot come from a clock here.
CLOCK_SKEW_MS: Final = 60_000

# Milliseconds since the Unix epoch. Every API process reads the same wall
# clock, so they agree on one allowance; tests pass their own.
Clock = Callable[[], int]


def wall_clock() -> int:
    return time.time_ns() // 1_000_000


@dataclass(frozen=True, slots=True)
class RateLimit:
    """`burst` requests at once, then one more each `interval`."""

    burst: int
    interval: timedelta

    def __post_init__(self) -> None:
        if type(self.burst) is not int or not 1 <= self.burst <= 1_000:
            raise ValueError("a burst is 1 to 1,000 requests")
        if type(self.interval) is not timedelta or not (
            timedelta(milliseconds=1) <= self.interval <= timedelta(days=1)
        ):
            raise ValueError("an interval is 1 millisecond to 1 day")

    @property
    def interval_ms(self) -> int:
        return self.interval // timedelta(milliseconds=1)


# One allowance per User and Operation. Operations belong to exactly one
# role, so each limit is that role's. Every Operation has a limit, so an
# entry point added later is limited the day it exists.
LIMITS: Mapping[Operation, RateLimit] = MappingProxyType(
    {
        # Each Question pays for embeddings and one or two model calls.
        Operation.ASK_QUESTIONS: RateLimit(5, timedelta(seconds=6)),
        Operation.MANAGE_OWN_CONVERSATIONS: RateLimit(30, timedelta(seconds=1)),
        Operation.CONFIGURE_SOURCES: RateLimit(10, timedelta(seconds=6)),
        # A synchronization reads a whole Source and embeds what changed.
        Operation.START_SYNCHRONIZATION_RUNS: RateLimit(3, timedelta(seconds=20)),
        Operation.RECOVER_JOBS: RateLimit(10, timedelta(seconds=6)),
        Operation.MANAGE_EVALUATION_DATASETS: RateLimit(10, timedelta(seconds=6)),
        # A paid evaluation asks the model hundreds of times.
        Operation.RUN_PAID_EVALUATION: RateLimit(1, timedelta(minutes=10)),
        Operation.MANAGE_POLICY: RateLimit(10, timedelta(seconds=6)),
        Operation.MANAGE_OPERATIONAL_CONFIGURATION: RateLimit(10, timedelta(seconds=6)),
    }
)


@dataclass(frozen=True, slots=True)
class RateDecision:
    """Whether a request may run now; if not, how long until one may."""

    allowed: bool
    retry_after: timedelta = timedelta(0)


@dataclass(frozen=True, slots=True)
class Step:
    """One decision and the full-again time stored after it."""

    decision: RateDecision
    full_at_ms: int | None


def decide(full_at_ms: int | None, now_ms: int, limit: RateLimit) -> Step:
    """GCRA: allow while the allowance is not yet used up.

    `full_at_ms` is when the allowance would be full again; None or a time
    already past means it is full now. Each allowed request moves that time
    one interval later; a request is refused while it would be more than a
    burst's worth of intervals ahead. `_DECIDE` below is the same steps in
    Redis, and the integration tests compare the two.

    No allowed request ever stores a time more than one burst ahead of its
    clock. A stored time more than `CLOCK_SKEW_MS` further ahead comes from a
    clock that jumped back or from a value nobody here wrote, so it is read
    as full, as a missing one is: otherwise it could lock its User out for as
    long as it says.
    """
    interval = limit.interval_ms
    furthest = now_ms + limit.burst * interval + CLOCK_SKEW_MS
    if full_at_ms is None or full_at_ms > furthest:
        start = now_ms
    else:
        start = max(full_at_ms, now_ms)
    full_at = start + interval
    allowed_from = full_at - limit.burst * interval
    if now_ms < allowed_from:
        wait = timedelta(milliseconds=allowed_from - now_ms)
        # A refused request uses nothing: the stored time stays as it was.
        return Step(RateDecision(allowed=False, retry_after=wait), full_at_ms)
    return Step(RateDecision(allowed=True), full_at)


# `decide` as one Redis step, so two API processes can never both take the
# last request of one allowance. The key expires when the allowance is full
# again, so idle Users leave nothing behind. A value that is not a number,
# or one further ahead than `decide` allows, is read as full, as a missing
# key is.
_DECIDE: Final = """
local now = tonumber(ARGV[1])
local interval = tonumber(ARGV[2])
local burst = tonumber(ARGV[3])
local skew = tonumber(ARGV[4])
local start = tonumber(redis.call('get', KEYS[1]))
if start == nil or start > now + burst * interval + skew or start < now then
    start = now
end
local full_at = start + interval
local allowed_from = full_at - burst * interval
if now < allowed_from then
    return {0, allowed_from - now}
end
redis.call('set', KEYS[1], string.format('%d', full_at), 'PX', full_at - now)
return {1, 0}
"""


class RateLimitsUnavailable(RuntimeError):
    """Redis did not answer, so no decision was made."""


class RateLimiter(Protocol):
    """Decides whether one User may run one Operation now."""

    async def check(self, operation: Operation, user_id: UserId) -> RateDecision:
        """The decision; an allowed request has used one of the allowance."""
        ...


def rate_key(operation: Operation, user_id: UserId) -> str:
    """The Redis key of one User's allowance for one Operation."""
    if type(operation) is not Operation:
        raise TypeError("the operation must be an Operation")
    if type(user_id) is not UserId:
        raise TypeError("the user must be a UserId")
    return f"{NAMESPACE}{operation.value}:{user_id.serialize()}"


@dataclass(frozen=True, slots=True)
class RedisRateLimiter:
    """Allowances as Redis keys, decided by `_DECIDE` in one step."""

    client: redis.asyncio.Redis
    limits: Mapping[Operation, RateLimit] = LIMITS
    clock: Clock = wall_clock

    async def check(self, operation: Operation, user_id: UserId) -> RateDecision:
        key = rate_key(operation, user_id)
        limit = self.limits[operation]
        now = self.clock()
        if type(now) is not int or now < 0:
            raise ValueError("the clock must give whole milliseconds since 1970")
        try:
            # redis-py types eval loosely; `_DECIDE` returns two integers.
            result = await self.client.eval(  # pyright: ignore[reportUnknownMemberType]
                _DECIDE,
                1,
                key,
                str(now),
                str(limit.interval_ms),
                str(limit.burst),
                str(CLOCK_SKEW_MS),
            )
        except (redis.RedisError, OSError, ValueError) as error:
            # ValueError: redis-py could not parse what came back.
            raise RateLimitsUnavailable(
                "the rate limit store did not answer"
            ) from error
        return checked_reply(result, limit)


def checked_reply(reply: object, limit: RateLimit) -> RateDecision:
    """The decision `_DECIDE` returned, or RateLimitsUnavailable for any other reply.

    A refusal never waits longer than a full burst and the clock skew, so a
    longer wait, like a reply of another shape, did not come from `_DECIDE`.
    """
    if type(reply) is not list or len(cast(list[object], reply)) != 2:
        raise RateLimitsUnavailable("the rate limit store gave an unexpected reply")
    allowed, wait_ms = cast(list[object], reply)
    if type(allowed) is not int or type(wait_ms) is not int:
        raise RateLimitsUnavailable("the rate limit store gave an unexpected reply")
    if allowed == 1 and wait_ms == 0:
        return RateDecision(allowed=True)
    longest = limit.burst * limit.interval_ms + CLOCK_SKEW_MS
    if allowed == 0 and 0 < wait_ms <= longest:
        return RateDecision(allowed=False, retry_after=timedelta(milliseconds=wait_ms))
    raise RateLimitsUnavailable("the rate limit store gave an unexpected reply")
```

Notes on the parts that are easy to misread:

- `decide` compares with `<`, not `<=`. At exactly "allowed from", the request runs. That is why request 5 at 10:00:00 in Block 1 runs.
- In Lua, `string.format('%d', full_at)` stores the time as whole digits, the same integer milliseconds `decide` works with, so `redis-cli GET` shows a readable number.
- `PX full_at - now` is the key's lifetime in milliseconds: it disappears when the allowance is full again (Block 1).
- `checked_reply` rejects `True` as a number on purpose: `type(...) is int` is false for `bool`, while `isinstance` would accept it.

**Check:** `.venv/bin/python -c "from knowledge_service.rate_limits import LIMITS; print(len(LIMITS))"` prints `9`.

## Step 3 — Test the arithmetic with a clock you control

**Coding step.** Create `tests/test_rate_limits.py`.

**In plain words:** these tests run the rule by itself, with made-up times, so they are instant and need no Redis. They show a burst passing and the next request waiting, refills one interval at a time, a long pause refilling only one burst, and refusals using nothing. A random-input test checks that no stretch of time ever lets through more than the limit allows. They also prove that a broken or odd Redis reply turns into "unavailable", never a crash.

| Test | What it proves |
|---|---|
| `test_a_burst_is_allowed_at_once_and_the_next_request_waits` | burst, then a wait of exactly one interval |
| `test_a_refused_request_uses_nothing` | hammering does not push the wait later |
| `test_the_allowance_refills_one_request_per_interval` | recovery, to the millisecond |
| `test_a_long_quiet_period_refills_only_one_burst` | no saving up |
| `test_a_clock_that_goes_back_within_the_skew_grants_nothing_extra` | Block 6, normal skew |
| `test_a_stored_time_beyond_a_full_burst_is_read_as_full` | Block 6, planted or far-jumped value |
| `test_no_window_ever_holds_more_than_a_burst_plus_its_refills` | property test over random timings |
| `test_every_operation_has_a_limit`, `test_the_documented_limits_hold` | Block 5; the numbers the threat model promises |
| `test_a_reply_decide_could_not_give_is_unavailable` and the next | Block 4, impossible replies |
| `test_a_store_that_does_not_answer_is_unavailable` | Block 4, every client failure |

The property test needs one sentence of explanation. Hypothesis generates random bursts, intervals, and gaps between requests. For every pair of allowed requests, the number allowed between them may not exceed the burst plus the refills that fit between their times. If `decide` ever leaked an extra request, Hypothesis would find and shrink a failing example.

```python
"""The rate limit arithmetic and its keys, with a clock the tests control."""

from datetime import timedelta

import pytest
import redis
from hypothesis import given
from hypothesis import strategies as st

from knowledge_service.identifiers import UserId
from knowledge_service.identity.context import user_id_for
from knowledge_service.rate_limits import (
    CLOCK_SKEW_MS,
    LIMITS,
    NAMESPACE,
    RateDecision,
    RateLimit,
    RateLimitsUnavailable,
    RedisRateLimiter,
    decide,
    rate_key,
)
from knowledge_service.roles import Operation

THREE_PER_SECOND = RateLimit(3, timedelta(seconds=1))
ALICE = user_id_for("https://issuer.example", "alice")
START = 1_800_000_000_000


def run(limit: RateLimit, times: list[int]) -> list[RateDecision]:
    """Each decision in turn, keeping what an allowed request stores."""
    stored: int | None = None
    decisions: list[RateDecision] = []
    for now in times:
        step = decide(stored, now, limit)
        stored = step.full_at_ms
        decisions.append(step.decision)
    return decisions


def allowed(decisions: list[RateDecision]) -> list[bool]:
    return [decision.allowed for decision in decisions]


def test_a_burst_is_allowed_at_once_and_the_next_request_waits() -> None:
    decisions = run(THREE_PER_SECOND, [START] * 4)

    assert allowed(decisions) == [True, True, True, False]
    assert decisions[3].retry_after == timedelta(seconds=1)


def test_a_refused_request_uses_nothing() -> None:
    decisions = run(THREE_PER_SECOND, [START] * 3 + [START + 400] * 5)

    assert allowed(decisions) == [True] * 3 + [False] * 5
    assert {d.retry_after for d in decisions[3:]} == {timedelta(milliseconds=600)}


def test_the_allowance_refills_one_request_per_interval() -> None:
    times = [START] * 3 + [START + 999, START + 1_000, START + 1_000, START + 2_000]

    assert allowed(run(THREE_PER_SECOND, times)) == [
        True,
        True,
        True,
        False,
        True,
        False,
        True,
    ]


def test_a_long_quiet_period_refills_only_one_burst() -> None:
    times = [START] + [START + 3_600_000] * 4

    assert allowed(run(THREE_PER_SECOND, times)) == [True, True, True, True, False]


def test_a_clock_that_goes_back_within_the_skew_grants_nothing_extra() -> None:
    times = [START] * 3 + [START - CLOCK_SKEW_MS] * 3

    assert allowed(run(THREE_PER_SECOND, times)) == [True] * 3 + [False] * 3


def test_a_stored_time_beyond_a_full_burst_is_read_as_full() -> None:
    # Only a clock that jumped back, or a value nobody here wrote, puts it there.
    beyond = START + 3_000 + CLOCK_SKEW_MS + 1
    step = decide(beyond, START, THREE_PER_SECOND)

    assert step.decision.allowed
    assert step.full_at_ms == START + 1_000


@given(
    burst=st.integers(1, 10),
    interval=st.integers(1, 5_000),
    gaps=st.lists(st.integers(0, 5_000), max_size=200),
)
def test_no_window_ever_holds_more_than_a_burst_plus_its_refills(
    burst: int, interval: int, gaps: list[int]
) -> None:
    limit = RateLimit(burst, timedelta(milliseconds=interval))
    times: list[int] = []
    now = START
    for gap in gaps:
        now += gap
        times.append(now)
    decisions = run(limit, times)
    passed = [t for t, d in zip(times, decisions, strict=True) if d.allowed]

    for i, first in enumerate(passed):
        for j in range(i, len(passed)):
            refills = (passed[j] - first) // interval
            assert j - i + 1 <= burst + refills


def test_every_operation_has_a_limit() -> None:
    assert set(LIMITS) == set(Operation)


def test_the_documented_limits_hold() -> None:
    # docs/threat-model.md promises these numbers for Questions.
    assert LIMITS[Operation.ASK_QUESTIONS] == RateLimit(5, timedelta(seconds=6))
    assert LIMITS[Operation.MANAGE_OWN_CONVERSATIONS] == RateLimit(
        30, timedelta(seconds=1)
    )


def test_a_question_has_less_room_than_managing_conversations() -> None:
    questions = LIMITS[Operation.ASK_QUESTIONS]
    conversations = LIMITS[Operation.MANAGE_OWN_CONVERSATIONS]

    assert questions.burst < conversations.burst
    assert questions.interval > conversations.interval


@pytest.mark.parametrize(
    ("burst", "interval"),
    [
        (0, timedelta(seconds=1)),
        (1_001, timedelta(seconds=1)),
        (True, timedelta(seconds=1)),
        (1, timedelta(0)),
        (1, timedelta(microseconds=999)),
        (1, timedelta(days=2)),
    ],
)
def test_a_limit_outside_its_bounds_is_refused(burst: int, interval: timedelta) -> None:
    with pytest.raises(ValueError, match=r"(burst|interval)"):
        RateLimit(burst, interval)


def test_the_key_names_only_the_operation_and_the_verified_user() -> None:
    key = rate_key(Operation.ASK_QUESTIONS, ALICE)

    assert key == f"{NAMESPACE}ask_questions:{ALICE.serialize()}"


def test_the_key_takes_no_plain_strings() -> None:
    with pytest.raises(TypeError):
        rate_key("ask_questions", ALICE)  # pyright: ignore[reportArgumentType]
    with pytest.raises(TypeError):
        rate_key(Operation.ASK_QUESTIONS, "alice")  # pyright: ignore[reportArgumentType]


class Unreachable:
    """A Redis client whose every call fails as a lost connection does."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    async def eval(self, *args: object) -> object:
        raise self.error


@pytest.mark.parametrize(
    "error",
    [
        redis.ConnectionError("down"),
        redis.TimeoutError("slow"),
        OSError("reset"),
        ValueError("invalid literal for int()"),
    ],
)
async def test_a_store_that_does_not_answer_is_unavailable(error: Exception) -> None:
    limiter = RedisRateLimiter(Unreachable(error), clock=lambda: START)  # pyright: ignore[reportArgumentType]

    with pytest.raises(RateLimitsUnavailable):
        await limiter.check(Operation.ASK_QUESTIONS, ALICE)


class Replying:
    """A Redis client that answers every call with `reply`."""

    def __init__(self, reply: object) -> None:
        self.reply = reply

    async def eval(self, *args: object) -> object:
        return self.reply


@pytest.mark.parametrize(
    "reply",
    [
        None,
        b"OK",
        [1],
        [1, 0, 0],
        [1, 5],
        [0, 0],
        [0, -1],
        [0, 3_000 + CLOCK_SKEW_MS + 1],
        [0, 10**20],
        [2, 0],
        ["1", "0"],
        [True, 0],
    ],
    ids=repr,
)
async def test_a_reply_decide_could_not_give_is_unavailable(reply: object) -> None:
    limiter = RedisRateLimiter(
        Replying(reply),  # pyright: ignore[reportArgumentType]
        limits=dict.fromkeys(Operation, THREE_PER_SECOND),
        clock=lambda: START,
    )

    with pytest.raises(RateLimitsUnavailable):
        await limiter.check(Operation.ASK_QUESTIONS, ALICE)


@pytest.mark.parametrize(
    ("reply", "decision"),
    [
        ([1, 0], RateDecision(allowed=True)),
        ([0, 1], RateDecision(False, timedelta(milliseconds=1))),
        ([0, 3_000], RateDecision(False, timedelta(seconds=3))),
        ([0, 3_000 + CLOCK_SKEW_MS], RateDecision(False, timedelta(seconds=63))),
    ],
)
async def test_a_reply_decide_could_give_is_its_decision(
    reply: object, decision: RateDecision
) -> None:
    limiter = RedisRateLimiter(
        Replying(reply),  # pyright: ignore[reportArgumentType]
        limits=dict.fromkeys(Operation, THREE_PER_SECOND),
        clock=lambda: START,
    )

    assert await limiter.check(Operation.ASK_QUESTIONS, ALICE) == decision


async def test_a_clock_that_is_not_whole_milliseconds_is_refused() -> None:
    limiter = RedisRateLimiter(Unreachable(OSError()), clock=lambda: 1.5)  # pyright: ignore[reportArgumentType]

    with pytest.raises(ValueError, match="clock"):
        await limiter.check(Operation.ASK_QUESTIONS, ALICE)


def test_user_ids_are_the_identifier_type() -> None:
    assert type(ALICE) is UserId
```

**Check:** `.venv/bin/python -m pytest -q tests/test_rate_limits.py` passes, 40 tests.

## Step 4 — Prove Redis decides the same, in one step

**Coding step.** Create `tests/test_rate_limits_integration.py`.

**In plain words:** these tests run the Lua copy of the rule in a real Redis and compare it with the Python rule on hundreds of random moments. They also send 50 requests at the same instant and require exactly one burst to pass. They check that a key expires when the allowance is full again, that a strange or planted value cannot lock anyone out, and that a Redis that is down gives "unavailable", not "unlimited".

The tests use Redis database 15 through `KNOWLEDGE_SERVICE_TEST_REDIS_URL`, like the lease tests, and each test uses a fresh random User. So runs never see each other's keys.

```python
"""Rate limits against a real Redis: the same decisions, in one step each."""

import asyncio
import os
import random
import socket
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
import redis.asyncio

from knowledge_service.identifiers import UserId
from knowledge_service.identity.context import user_id_for
from knowledge_service.leases import lease_client
from knowledge_service.rate_limits import (
    RateLimit,
    RateLimitsUnavailable,
    RedisRateLimiter,
    decide,
    rate_key,
)
from knowledge_service.roles import Operation

pytestmark = pytest.mark.integration

REDIS_URL_ENV = "KNOWLEDGE_SERVICE_TEST_REDIS_URL"
ASK = Operation.ASK_QUESTIONS
START = 1_800_000_000_000


class Clock:
    """Milliseconds since 1970 that move only when a test moves them."""

    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> int:
        return self.now


@pytest.fixture
def redis_url() -> str:
    configured = os.environ.get(REDIS_URL_ENV)
    if not configured:
        pytest.skip(f"set {REDIS_URL_ENV} to a disposable Redis server")
    return configured


@pytest.fixture
async def client(redis_url: str) -> AsyncIterator[redis.asyncio.Redis]:
    connection = lease_client(redis_url)
    try:
        yield connection
    finally:
        await connection.aclose()


def someone() -> UserId:
    return user_id_for("https://issuer.example", f"test-{uuid.uuid4().hex}")


def limiter(
    client: redis.asyncio.Redis, clock: Clock, limit: RateLimit
) -> RedisRateLimiter:
    return RedisRateLimiter(client, limits=dict.fromkeys(Operation, limit), clock=clock)


async def test_redis_decides_exactly_as_the_python_steps(
    client: redis.asyncio.Redis,
) -> None:
    rng = random.Random(1103)  # noqa: S311 - a seeded, reproducible scenario
    for _ in range(20):
        limit = RateLimit(
            rng.randint(1, 6), timedelta(milliseconds=rng.randint(1, 900))
        )
        clock = Clock()
        limits = limiter(client, clock, limit)
        user = someone()
        stored: int | None = None
        for _ in range(60):
            clock.now += rng.choice(
                [0, 0, 1, rng.randint(0, 2_000), -rng.randint(0, 500)]
            )
            expected = decide(stored, clock.now, limit)
            stored = expected.full_at_ms

            actual = await limits.check(ASK, user)

            assert actual == expected.decision


async def test_a_planted_far_future_value_never_locks_a_user_out(
    client: redis.asyncio.Redis,
) -> None:
    limits = limiter(client, Clock(), RateLimit(2, timedelta(seconds=10)))
    user = someone()
    # No expiry, as a value written by hand would have.
    await client.set(rate_key(ASK, user), str(START + 10**12))

    decision = await limits.check(ASK, user)

    assert decision.allowed
    assert 0 < await client.pttl(rate_key(ASK, user)) <= 10_000


async def test_many_requests_at_once_take_exactly_one_burst(
    client: redis.asyncio.Redis,
) -> None:
    limits = limiter(client, Clock(), RateLimit(5, timedelta(seconds=10)))
    user = someone()

    decisions = await asyncio.gather(*(limits.check(ASK, user) for _ in range(50)))

    assert sum(decision.allowed for decision in decisions) == 5


async def test_each_user_and_operation_has_its_own_allowance(
    client: redis.asyncio.Redis,
) -> None:
    limits = limiter(client, Clock(), RateLimit(1, timedelta(seconds=10)))
    alice, bob = someone(), someone()

    first = await limits.check(ASK, alice)
    again = await limits.check(ASK, alice)
    other_user = await limits.check(ASK, bob)
    other_operation = await limits.check(Operation.RECOVER_JOBS, alice)

    assert [first.allowed, again.allowed] == [True, False]
    assert other_user.allowed
    assert other_operation.allowed


async def test_the_key_lives_until_the_allowance_is_full_again(
    client: redis.asyncio.Redis,
) -> None:
    limits = limiter(client, Clock(), RateLimit(3, timedelta(seconds=10)))
    user = someone()

    for _ in range(2):
        await limits.check(ASK, user)

    ttl = await client.pttl(rate_key(ASK, user))
    assert 19_000 < ttl <= 20_000


async def test_a_value_that_is_not_a_number_is_read_as_full(
    client: redis.asyncio.Redis,
) -> None:
    limits = limiter(client, Clock(), RateLimit(2, timedelta(seconds=10)))
    user = someone()
    await client.set(rate_key(ASK, user), "not a number", px=60_000)

    decisions = [await limits.check(ASK, user) for _ in range(3)]

    assert [d.allowed for d in decisions] == [True, True, False]


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


async def test_a_redis_that_is_down_is_unavailable_not_unlimited() -> None:
    client = lease_client(f"redis://127.0.0.1:{closed_port()}/0")
    try:
        limits = limiter(client, Clock(), RateLimit(1, timedelta(seconds=1)))
        with pytest.raises(RateLimitsUnavailable):
            await limits.check(ASK, someone())
    finally:
        await client.aclose()
```

**Check:**

```text
make redis-up
KNOWLEDGE_SERVICE_TEST_REDIS_URL=redis://127.0.0.1:6380/15 \
  .venv/bin/python -m pytest -q -m integration tests/test_rate_limits_integration.py
```

Expect 7 passed. Without the variable they skip, which is not a pass.

## Step 5 — Check the allowance in the app

**Coding step.** Edit `src/knowledge_service/app.py`.

**In plain words:** every route that changes something or spends money will now ask "does this person still have room for this operation?" right after it learns who they are and that they may do it. It asks before it reads anything else from the request. A "no" becomes a 429 that says how many seconds to wait. A limiter that cannot answer becomes a 503. The chat completions adapter does the same and answers in OpenAI's error shape.

| Change | Where | Why |
|---|---|---|
| imports `math`, `timedelta`, `RateLimiter`, `RateLimitsUnavailable` | top of file | used below |
| `_RateLimited` exception | next to `_BodyTooLarge` | carries a refusal out of a route, like the others |
| `rate_limited_refusal` | after `ANSWERING_UNAVAILABLE` | 429 `rate_limited` with `Retry-After`, rounded up, at least 1 |
| `rate_limiter` parameter | `create_app` signature and docstring | Block 7 |
| `permit` and `over_limit`; `admit` calls `permit` | inside `create_app` | the three checks in order (Block 5); fail closed (Block 4) |
| handler for `_RateLimited` | next to the other handlers | the native error shape |
| `compatible_caller(..., limited=...)` | the OpenAI adapter | same order, OpenAI shape |
| 8 routes call `permit` | every limited native route | Block 5 |
| `429` in `error_responses(...)` | the same routes' decorators | OpenAPI documents it |

**5a. Imports.** Change the `datetime` import, add `math`, and add the new module:

```python
import logging
import math
import re
```

```python
from datetime import UTC, datetime, timedelta
```

```python
from knowledge_service.persistence.sources import SourceRecord
from knowledge_service.rate_limits import RateLimiter, RateLimitsUnavailable
from knowledge_service.roles import Operation, PermissionDenied, require
```

**5b. The exception and the 429.** After `class _BodyTooLarge`:

```python
class _RateLimited(Exception):
    def __init__(self, refusal: Refusal) -> None:
        self.refusal = refusal
```

After `ANSWERING_UNAVAILABLE = Refusal(...)`:

```python
def rate_limited_refusal(retry_after: timedelta) -> Refusal:
    """429 with the whole seconds until the caller's next request may run."""
    seconds = max(1, math.ceil(retry_after.total_seconds()))
    return Refusal(
        429,
        "rate_limited",
        "Too many requests for this operation; try again later",
        {"Retry-After": str(seconds)},
    )
```

`Retry-After` takes whole seconds. A wait of 5.001 seconds must say 6: saying 5 would send the client back too early to be refused again.

**5c. The parameter.** Add it last in the `create_app` signature and extend the docstring:

```python
    compatible_model: CompatibleModel | None = None,
    rate_limiter: RateLimiter | None = None,
) -> FastAPI:
    """The HTTP application.

    Every `/v1` endpoint needs a bearer token and the role that permits its
    operation: without an `authenticator` they answer 503, and the reader or
    owner is only ever the one in the context it returns. Every endpoint
    that changes something or spends money also asks `rate_limiter` whether
    the caller has room for one more; without one nothing is limited, which
    only tests use: `create_service` always passes one.
    """
```

**5d. `permit` and `over_limit`.** Replace the body of `admit` and add the two helpers right after it:

```python
        caller = await permit(request, operation)
        return caller, await read_question(request)

    async def permit(request: Request, operation: Operation) -> Caller:
        """The caller, their permission, then their allowance, in that order.

        The allowance is the verified User's, so nothing in the request can
        choose or share another; a caller without the role uses none.
        """
        caller = await authenticate(request)
        require(caller.roles, operation)
        refusal = await over_limit(caller, operation)
        if refusal is not None:
            raise _RateLimited(refusal)
        return caller

    async def over_limit(caller: Caller, operation: Operation) -> Refusal | None:
        """None while the caller has room; a refusal when they have none.

        A limit that cannot be checked refuses the request: a Redis outage
        must not turn into unlimited paid work.
        """
        if rate_limiter is None:
            return None
        try:
            decision = await rate_limiter.check(operation, caller.reader.user_id)
        except RateLimitsUnavailable:
            logger.warning("rate limits unavailable: %s", operation)
            return failure_refusal(FailureKind.DEPENDENCY)
        if decision.allowed:
            return None
        logger.info("request rate limited: %s", operation)
        return rate_limited_refusal(decision.retry_after)
```

`over_limit` returns a refusal instead of raising one, because the OpenAI adapter must answer it in another shape (5f). The log lines name only the operation, never the User. The telemetry rules in `docs/security.md` allow names and outcomes, not identities.

**5e. The handler.** Next to `body_too_large_handler`:

```python
    @app.exception_handler(_RateLimited)
    async def rate_limited_handler(
        request: Request, limited: _RateLimited
    ) -> JSONResponse:
        return native_error(limited.refusal, request_id_from(request))
```

**5f. The OpenAI adapter.** Give `compatible_caller` a `limited` flag and check the allowance after the role:

```python
    async def compatible_caller(
        request: Request, *, limited: bool = False
    ) -> Caller | Refusal:
        """Who, whether they may ask, and, if `limited`, whether they have room.

        The checks of the native routes, in their order. A refusal is
        returned rather than raised, so the adapter answers it in OpenAI's
        error shape.
        """
```

```python
        except PermissionDenied as denied:
            logger.info("request not permitted: %s", denied.operation)
            return FORBIDDEN
        if limited:
            refusal = await over_limit(caller, Operation.ASK_QUESTIONS)
            if refusal is not None:
                return refusal
        return caller
```

Only chat completions passes `limited=True`. Listing models stays a cheap `GET`:

```python
        # Who, then whether they may, then whether they have room, then what
        # they send: the body is not read for a caller who may not ask.
        caller = await compatible_caller(request, limited=True)
```

**5g. The eight native routes.** In each of these, replace the two lines `caller = await authenticate(request)` and `require(caller.roles, Operation.X)` with one `permit` call, and add `429` to the route's `error_responses(...)`:

| Route | Function | New line |
|---|---|---|
| `DELETE /v1/conversations/{conversation_id}` | `delete_own_conversation` | `caller = await permit(request, Operation.MANAGE_OWN_CONVERSATIONS)` |
| `PUT .../feedback` | `rate_own_answer` | same |
| `DELETE .../feedback` | `remove_own_rating` | same |
| `POST /v1/jobs/{job_id}/retry` and `/cancel` | `decide` (shared) | `caller = await permit(request, Operation.RECOVER_JOBS)` |
| `POST /v1/sources` | `register_source` | `caller = await permit(request, Operation.CONFIGURE_SOURCES)` |
| `PATCH /v1/sources/{source_id}` | `change_source` | same |
| `POST .../enable` and `/disable` | `switch` (shared) | same |
| `POST /v1/sources/{source_id}/synchronizations` | `start_synchronization` | `caller = await permit(request, Operation.START_SYNCHRONIZATION_RUNS)` |

`/v1/questions` needs no edit: it already goes through `admit`. Leave every `GET` route as it is. For example, the Conversation delete becomes:

```python
    @app.delete(
        "/v1/conversations/{conversation_id}",
        status_code=204,
        responses=error_responses(429),
    )
    async def delete_own_conversation(
        request: Request, conversation_id: Identifier
    ) -> Response:
        # Who, then whether they may, then which Conversation: the ID is not
        # even parsed for a caller who may not delete Conversations.
        caller = await permit(request, Operation.MANAGE_OWN_CONVERSATIONS)
```

The `error_responses` changes, route by route: `()` becomes `(429)` for the Conversation delete. `(404, 413)` becomes `(404, 413, 429)` for the rating. `(404)` becomes `(404, 429)` for removing a rating, enable, and disable. `(404, 409)` becomes `(404, 409, 429)` for retry, cancel, and starting a synchronization. `(409, 413)` becomes `(409, 413, 429)` for registering a Source. `(404, 409, 413)` becomes `(404, 409, 413, 429)` for changing one.

**Check:** `grep -c "await permit(" src/knowledge_service/app.py` prints `9` (eight routes plus `admit`). `.venv/bin/pyright src` reports 0 errors.

## Step 6 — Update the documented errors

**Coding step.** Edit `tests/test_api_routes.py`.

**In plain words:** one existing test lists, route by route, every error status the API documents. You just documented 429 on ten more routes, so the list must say so. Otherwise the test fails, which is exactly its job.

Replace the `ROUTE_ERRORS` table with:

```python
ROUTE_ERRORS = {
    ("POST", "/v1/questions"): {413, 429},
    ("DELETE", "/v1/conversations/{conversation_id}"): {429},
    (
        "PUT",
        "/v1/conversations/{conversation_id}/messages/{message_id}/feedback",
    ): {404, 413, 429},
    (
        "DELETE",
        "/v1/conversations/{conversation_id}/messages/{message_id}/feedback",
    ): {404, 429},
    ("GET", "/v1/jobs/{job_id}"): {404},
    ("GET", "/v1/job-decisions"): set[int](),
    ("POST", "/v1/jobs/{job_id}/retry"): {404, 409, 429},
    ("POST", "/v1/jobs/{job_id}/cancel"): {404, 409, 429},
    ("GET", "/v1/sources"): set[int](),
    ("POST", "/v1/sources"): {409, 413, 429},
    ("GET", "/v1/sources/{source_id}"): {404},
    ("PATCH", "/v1/sources/{source_id}"): {404, 409, 413, 429},
    ("POST", "/v1/sources/{source_id}/enable"): {404, 429},
    ("POST", "/v1/sources/{source_id}/disable"): {404, 429},
    ("POST", "/v1/sources/{source_id}/synchronizations"): {404, 409, 429},
    ("GET", "/v1/sources/{source_id}/synchronizations"): {404},
}
```

**Check:** `.venv/bin/python -m pytest -q tests/test_api_routes.py` passes.

## Step 7 — Test the limits over HTTP

**Coding step.** Create `tests/test_app_rate_limits.py`.

**In plain words:** these tests run the real app with the real token checks and a stand-in limiter. The stand-in uses the same rule as Redis on a clock the test moves. They send real HTTP requests and check who gets a 429 and when. They also prove that headers cannot move a request to another person's allowance, that a refused caller's body is never read, and that a limiter that cannot answer stops the request with 503.

The stand-ins:

| Name | Behaves like |
|---|---|
| `Limits` | Redis, but in a dict, decided by the same `decide`, with `now` the test moves |
| `Refusing` | a limiter with no room for anyone; records which operations it was asked about |
| `Down` | a limiter whose Redis does not answer |

The tokens come from `test_authorization_context.verified`, like the other app tests: alice (user), a second token for alice with other groups, bob, carol (content-manager), dave (administrator), and erin (user and content-manager).

| Group | Tests |
|---|---|
| Which routes count (Block 5) | every served non-`GET` route answers 429 when refused, and asks about its own Operation; every `GET` route never asks; chat completions in OpenAI's shape; listing models not limited |
| Bursts and recovery (Block 1) | a burst then `Retry-After` of one interval; one more after one interval; `Retry-After` rounds up; a refused body is never read |
| Role-specific (Block 5) | erin's Questions and Source changes are separate; starting syncs has less room than asking; a 401 or 403 uses no allowance |
| No spoofing (Block 2) | headers and query naming bob change nothing; another token for alice shares her allowance |
| Redis down (Block 4) | 503 with `Retry-After: 5` and the store untouched; the same in OpenAI's shape |

```python
"""Rate limits at the HTTP boundary: who is counted, for what, and when.

The app runs with the real `Authenticator` and a limiter that keeps its
allowances in a dict and decides with the same `decide` as Redis, on a
clock the tests move. Redis itself runs in `test_rate_limits_integration.py`.
"""

import math
from datetime import timedelta
from typing import Any

import httpx
import pytest

from knowledge_service.api_routes import ROUTES, Method, Route, RouteStatus
from knowledge_service.app import create_app, rate_limited_refusal
from knowledge_service.identifiers import UserId
from knowledge_service.identity.context import Authenticator, user_id_for
from knowledge_service.rate_limits import (
    LIMITS,
    RateDecision,
    RateLimitsUnavailable,
    decide,
)
from knowledge_service.roles import PERMISSIONS, ApplicationRole, Operation
from test_app_authentication import Deleting
from test_authorization_context import ALICE, ISSUER, POLICY, Verifier, verified

ID = "0190a3a0-0000-7000-8000-000000000016"
START = 1_800_000_000_000
CHAT = "/openai/v1/chat/completions"
ROLE_TOKENS = {
    ApplicationRole.USER: "alice-token",
    ApplicationRole.CONTENT_MANAGER: "manager-token",
    ApplicationRole.ADMINISTRATOR: "admin-token",
}
TOKENS = {
    "alice-token": verified(),
    "alice-other-token": verified(azp="open-webui", groups=["/sales"]),
    "bob-token": verified(sub="bob"),
    "manager-token": verified(sub="carol", realm_access={"roles": ["content-manager"]}),
    "admin-token": verified(sub="dave", realm_access={"roles": ["administrator"]}),
    "both-token": verified(
        sub="erin", realm_access={"roles": ["user", "content-manager"]}
    ),
}


class Limits:
    """Allowances in a dict, decided as Redis decides them."""

    def __init__(self) -> None:
        self.now = START
        self.stored: dict[tuple[Operation, UserId], int | None] = {}
        self.calls: list[tuple[Operation, UserId]] = []

    async def check(self, operation: Operation, user_id: UserId) -> RateDecision:
        self.calls.append((operation, user_id))
        key = (operation, user_id)
        step = decide(self.stored.get(key), self.now, LIMITS[operation])
        self.stored[key] = step.full_at_ms
        return step.decision

    def wait(self, operation: Operation) -> None:
        self.now += LIMITS[operation].interval_ms


class Refusing:
    """A limiter with no room for anyone, recording who it was asked about."""

    def __init__(self) -> None:
        self.calls: list[Operation] = []

    async def check(self, operation: Operation, user_id: UserId) -> RateDecision:
        self.calls.append(operation)
        return RateDecision(allowed=False, retry_after=LIMITS[operation].interval)


class Down:
    """A limiter whose Redis does not answer."""

    async def check(self, operation: Operation, user_id: UserId) -> RateDecision:
        raise RateLimitsUnavailable("down")


def app_with(limiter: Any, **parts: Any) -> Any:
    return create_app(
        authenticator=Authenticator(Verifier(TOKENS), POLICY),
        rate_limiter=limiter,
        **parts,
    )


async def call(
    app: Any, method: str, path: str, token: str | None, **extra: Any
) -> httpx.Response:
    headers = dict(extra.pop("headers", {}))
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as http:
        return await http.request(method, path, headers=headers, **extra)


def served(route: Route) -> bool:
    return route.status is RouteStatus.SERVED


LIMITED = [r for r in ROUTES if served(r) and r.method is not Method.GET]
UNLIMITED = [r for r in ROUTES if served(r) and r.method is Method.GET]


def path_of(route: Route) -> str:
    path = route.path
    for name in ("conversation_id", "message_id", "job_id", "source_id"):
        path = path.replace("{" + name + "}", ID)
    return path


def token_for(operation: Operation) -> str:
    role = next(role for role, ops in PERMISSIONS.items() if operation in ops)
    return ROLE_TOKENS[role]


def ask(app: Any, bearer: str | None = "alice-token", **extra: Any) -> Any:
    return call(app, "POST", "/v1/questions", bearer, json={"text": "Why?"}, **extra)


# --- Which routes count ----------------------------------------------------------


@pytest.mark.parametrize("route", LIMITED, ids=lambda r: f"{r.method} {r.path}")
async def test_every_route_that_changes_or_spends_is_limited(route: Route) -> None:
    limiter = Refusing()

    response = await call(
        app_with(limiter), route.method, path_of(route), token_for(route.operation)
    )

    assert response.status_code == 429
    assert response.json()["code"] == "rate_limited"
    assert limiter.calls == [route.operation]


@pytest.mark.parametrize("route", UNLIMITED, ids=lambda r: f"{r.method} {r.path}")
async def test_reading_routes_are_not_limited(route: Route) -> None:
    limiter = Refusing()

    response = await call(
        app_with(limiter), route.method, path_of(route), token_for(route.operation)
    )

    assert response.status_code != 429
    assert limiter.calls == []


async def test_a_chat_completion_is_limited_as_a_question_in_openais_shape() -> None:
    limiter = Refusing()

    response = await call(app_with(limiter), "POST", CHAT, "alice-token", json={})

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    assert response.headers["Retry-After"] == "6"
    assert "X-Request-ID" in response.headers
    assert limiter.calls == [Operation.ASK_QUESTIONS]


async def test_listing_models_is_not_limited() -> None:
    limiter = Refusing()

    response = await call(app_with(limiter), "GET", "/openai/v1/models", "alice-token")

    assert response.status_code == 200
    assert limiter.calls == []


# --- Bursts and recovery --------------------------------------------------------


async def test_a_burst_of_questions_then_a_wait_of_one_interval() -> None:
    app = app_with(Limits())
    burst = LIMITS[Operation.ASK_QUESTIONS].burst

    statuses = [(await ask(app)).status_code for _ in range(burst + 1)]
    refused = await ask(app)

    assert statuses[:burst] == [503] * burst  # no streamer: past the limit
    assert statuses[burst] == 429
    assert refused.headers["Retry-After"] == str(
        math.ceil(LIMITS[Operation.ASK_QUESTIONS].interval.total_seconds())
    )


async def test_after_one_interval_one_more_question_runs() -> None:
    limiter = Limits()
    app = app_with(limiter)
    for _ in range(LIMITS[Operation.ASK_QUESTIONS].burst):
        await ask(app)

    limiter.wait(Operation.ASK_QUESTIONS)
    first, second = await ask(app), await ask(app)

    assert [first.status_code, second.status_code] == [503, 429]


async def test_a_refused_body_is_never_read() -> None:
    app = app_with(Refusing())

    response = await call(
        app, "POST", "/v1/questions", "alice-token", content=b"{" * 100_000
    )

    assert response.status_code == 429


@pytest.mark.parametrize(
    ("wait_ms", "header"),
    [(1, "1"), (999, "1"), (1_000, "1"), (1_001, "2"), (5_001, "6")],
)
def test_retry_after_rounds_up_to_whole_seconds(wait_ms: int, header: str) -> None:
    refusal = rate_limited_refusal(timedelta(milliseconds=wait_ms))

    assert refusal.headers == {"Retry-After": header}


# --- Role-specific limits ---------------------------------------------------------


async def test_each_operation_has_its_own_allowance_for_the_same_person() -> None:
    app = app_with(Limits())
    for _ in range(LIMITS[Operation.ASK_QUESTIONS].burst):
        await ask(app, "both-token")

    question = await ask(app, "both-token")
    source = await call(app, "POST", f"/v1/sources/{ID}/disable", "both-token")

    assert question.status_code == 429
    assert source.status_code == 503  # no Source store: past the limit


async def test_starting_synchronizations_has_less_room_than_asking() -> None:
    app = app_with(Limits())
    path = f"/v1/sources/{ID}/synchronizations"
    sync_burst = LIMITS[Operation.START_SYNCHRONIZATION_RUNS].burst

    syncs = [
        (await call(app, "POST", path, "manager-token")).status_code
        for _ in range(sync_burst + 1)
    ]
    asks = [(await ask(app)).status_code for _ in range(sync_burst + 1)]

    assert syncs.count(429) == 1
    assert asks.count(429) == 0


async def test_a_caller_refused_by_role_or_token_uses_no_allowance() -> None:
    limiter = Limits()
    app = app_with(limiter)

    no_role = [(await ask(app, "manager-token")).status_code for _ in range(10)]
    no_token = [(await ask(app, None)).status_code for _ in range(10)]
    bad_token = [(await ask(app, "forged")).status_code for _ in range(10)]

    assert set(no_role) == {403}
    assert set(no_token) == {401}
    assert set(bad_token) == {401}
    assert limiter.calls == []


# --- No identity spoofing --------------------------------------------------------


async def test_the_allowance_is_the_verified_users_whatever_the_request_says() -> None:
    limiter = Limits()
    app = app_with(limiter)
    bob = str(user_id_for(ISSUER, "bob").value)
    spoof = {
        "X-User-ID": bob,
        "X-Forwarded-For": "203.0.113.9",
        "X-Real-IP": "203.0.113.9",
        "Forwarded": "for=203.0.113.9",
    }

    for _ in range(LIMITS[Operation.ASK_QUESTIONS].burst):
        await ask(app, headers=spoof, params={"user_id": bob})
    alice_again = await ask(app, headers={"X-User-ID": bob})
    bob_himself = await ask(app, "bob-token")

    assert alice_again.status_code == 429
    assert bob_himself.status_code == 503
    users = {user for _, user in limiter.calls}
    assert users == {user_id_for(ISSUER, ALICE), user_id_for(ISSUER, "bob")}


async def test_another_token_for_the_same_user_shares_the_allowance() -> None:
    app = app_with(Limits())
    for _ in range(LIMITS[Operation.ASK_QUESTIONS].burst):
        await ask(app, "alice-token")

    response = await ask(app, "alice-other-token")

    assert response.status_code == 429


# --- Redis down ----------------------------------------------------------------


async def test_limits_that_cannot_be_checked_refuse_and_change_nothing() -> None:
    store = Deleting()
    app = app_with(Down(), conversations=store)

    response = await call(app, "DELETE", f"/v1/conversations/{ID}", "alice-token")

    assert response.status_code == 503
    assert response.json()["code"] == "dependency_unavailable"
    assert response.headers["Retry-After"] == "5"
    assert store.calls == []


async def test_a_chat_completion_with_limits_down_is_refused_in_openais_shape() -> None:
    response = await call(app_with(Down()), "POST", CHAT, "alice-token", json={})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"
```

Two details. The `LIMITED` and `UNLIMITED` lists are built from `api_routes.ROUTES`, the table of every route. A new served write route, such as an agent route in M11, is tested the moment it is listed. In the burst tests, the requests that pass answer 503 because no streamer or store is given. That is fine: 503 means "got past the limit", and the test only needs to tell that apart from 429.

**Check:** `.venv/bin/python -m pytest -q tests/test_app_rate_limits.py` passes, 33 tests.

## Step 8 — Wire Redis into the service

**Coding step.** Edit `src/knowledge_service/service.py`, the `Makefile`, `tests/test_service.py`, and `tests/test_service_integration.py`.

**In plain words:** the real service now refuses to start without a Redis address. It builds a Redis client that gives up after half a second, hands the app a limiter backed by that client, and closes the client on shutdown. `make api` passes the local Redis address. The service tests check the refusal and the wiring, and one integration test logs in as a real Keycloak user and is stopped by real Redis.

**8a. `service.py`.** Imports:

```python
from knowledge_service.job_reporting import DatabaseJobReports
from knowledge_service.leases import lease_client
from knowledge_service.rate_limits import RedisRateLimiter
```

A constant next to `READINESS_TIMEOUT_SECONDS`:

```python
READINESS_TIMEOUT_SECONDS = 2.0
# A rate limit is checked before each costly request, so a Redis that hangs
# must refuse quickly rather than hold the request for seconds.
RATE_LIMIT_TIMEOUT_SECONDS = 0.5
```

The refusal, after the model key check:

```python
    if settings.redis_url is None:
        raise ServiceConfigurationError("KNOWLEDGE_SERVICE_REDIS_URL is required")
```

The client, after `openai = AsyncOpenAI(...)`:

```python
    limits_redis = lease_client(
        settings.redis_url.get_secret_value(),
        connect_timeout_seconds=RATE_LIMIT_TIMEOUT_SECONDS,
        socket_timeout_seconds=RATE_LIMIT_TIMEOUT_SECONDS,
    )
```

The limiter, last in the `create_app(...)` call:

```python
        compatible_model=settings.compatible_model(),
        rate_limiter=RedisRateLimiter(limits_redis),
    )
```

And in `lifespan`, close it after the OpenAI client:

```python
            await openai.close()
            await limits_redis.aclose()
```

`settings.redis_url` already exists: the worker reads it for the queue. It is a `SecretStr` because a Redis URL can hold a password, so it is unwrapped only here.

**8b. `Makefile`.** In the `api` target, add the Redis URL after the issuer line, and say in the help text that Redis must run:

```make
api: ## Serve the API on 127.0.0.1:8000 against the demo database (needs redis-up)
```

```make
	KNOWLEDGE_SERVICE_REDIS_URL="$${KNOWLEDGE_SERVICE_REDIS_URL:-$(LOCAL_REDIS_URL)}" \
```

`LOCAL_REDIS_URL` is already defined for the worker, as `redis://127.0.0.1:6380/0`.

**8c. `tests/test_service.py`.** Every test there builds the service from the `settings()` helper, which must now include a Redis URL. Nothing listens on port 1, like the database and issuer it already uses:

```python
UNREACHABLE_REDIS = "redis://127.0.0.1:1/0"
```

```python
        "redis_url": SecretStr(UNREACHABLE_REDIS),
```

Add the imports and two tests after `test_the_service_refuses_to_start_without_a_model_key`:

```python
from knowledge_service import service
from knowledge_service.rate_limits import RedisRateLimiter
```

```python
def test_the_service_refuses_to_start_without_redis() -> None:
    # Without Redis there is nowhere to keep rate limits.
    with pytest.raises(ServiceConfigurationError, match="REDIS_URL"):
        create_service(settings(redis_url=None))


def test_the_service_keeps_rate_limits_in_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parts: dict[str, Any] = {}

    def capture(**given: Any) -> FastAPI:
        parts.update(given)
        return FastAPI()

    monkeypatch.setattr(service, "create_app", capture)
    create_service(settings())

    assert type(parts["rate_limiter"]) is RedisRateLimiter
```

The second test replaces `create_app` for a moment to see what `create_service` hands it. Without it, deleting the `rate_limiter=` line would pass every other test, because `None` means "no limits" (Block 7).

**8d. `tests/test_service_integration.py`.** Its `service` fixture builds the real service and would now refuse to start. Give it the test Redis through a new fixture that also clears old rate keys, so a run right after another starts with full allowances. Then add one end-to-end test.

Imports and constants:

```python
import logging
import os
from collections.abc import AsyncIterator, Iterator
```

```python
from knowledge_service.compatibility.models import DEFAULT_MODEL_ID
from knowledge_service.leases import lease_client
from knowledge_service.rate_limits import LIMITS, NAMESPACE
from knowledge_service.roles import Operation
```

```python
pytestmark = pytest.mark.integration

REDIS_URL_ENV = "KNOWLEDGE_SERVICE_TEST_REDIS_URL"
CONVERSATION = "0190a3a0-0000-7000-8000-000000000016"
```

The fixtures:

```python
@pytest.fixture
async def redis_url() -> str:
    """The test Redis, with no rate limit left over from an earlier run."""
    configured = os.environ.get(REDIS_URL_ENV)
    if not configured:
        pytest.skip(f"set {REDIS_URL_ENV} to a disposable Redis server")
    client = lease_client(configured)
    try:
        # redis-py leaves the keyword arguments of KEYS untyped.
        keys = await client.keys(f"{NAMESPACE}*")  # pyright: ignore[reportUnknownMemberType]
        if keys:
            await client.delete(*keys)
    finally:
        await client.aclose()
    return configured


@pytest.fixture
async def service(migrated_database: str, redis_url: str) -> AsyncIterator[FastAPI]:
    app = create_service(
        Settings(
            database_url=SecretStr(migrated_database),
            model_api_key=SecretStr("not-a-real-key"),
            oidc_issuer=ISSUER,
            redis_url=SecretStr(redis_url),
        )
    )
```

The test, at the end of the file:

```python
async def test_a_real_users_changes_are_limited_in_redis(
    keycloak: httpx.AsyncClient, service: FastAPI
) -> None:
    token = await token_of(keycloak, "alice")
    burst = LIMITS[Operation.MANAGE_OWN_CONVERSATIONS].burst

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=service), base_url="http://test"
    ) as client:
        statuses = [
            (
                await client.delete(
                    f"/v1/conversations/{CONVERSATION}",
                    headers={"Authorization": f"Bearer {token}"},
                )
            ).status_code
            for _ in range(burst + 1)
        ]

    assert statuses == [204] * burst + [429]
```

It deletes a Conversation that does not exist, 31 times. Deleting answers 204 whether or not anything was deleted (M07-T16), and nothing here calls the paid model. The 31st answer is the 429 from real Redis, keyed by alice's real Keycloak identity.

**Check:** `.venv/bin/python -m pytest -q tests/test_service.py` passes. With Keycloak, PostgreSQL, and Redis running, `make test-integration` includes `test_a_real_users_changes_are_limited_in_redis` and it passes.

## Step 9 — Update the documentation

**No coding in this step.** Four documents describe behaviour this lesson changed. Edit only the sentences shown.

**`docs/threat-model.md`.** Replace the Question flood row:

```markdown
| A Question floods the model to run up cost | Context and token budgets and one deadline per stream; each User may start 5 Questions at once and one more every 6 seconds, through `/v1/questions` and the chat completions adapter alike, counted in Redis under the verified User's ID (`rate_limits`); when Redis does not answer, the Question is refused with 503, never run unlimited | A daily token or cost budget per User; the limit counts requests, not tokens |
```

In the "A client with no identity reads or spends" row, change the last two cells to:

```markdown
without an authenticator the endpoints answer 503; every route that changes something or spends money checks the caller's allowance for its operation after the role and before the body or ID, so a refused caller uses no allowance and a limited one causes no work | Limits on requests that fail authentication; they cost one token check each, and unknown key IDs refresh the keys at most once per 30 seconds |
```

In the Known gaps item about `rate_message`, replace "with no limit until M09-T10." with:

```text
at most 30 at once and one a second per User, the `manage_own_conversations` limit.
```

Replace "- There are no rate limits until M09-T10." with:

```markdown
- Rate limits count requests per User and operation, not model tokens or money, and reading routes (`GET`) have none. API processes decide with their own clocks, so a clock that is d seconds ahead lets about d divided by the interval more requests through, and a stored time more than a burst plus one minute ahead (`CLOCK_SKEW_MS`) is read as full, so a clock that jumps back further gives its User one fresh burst. An allowance is used when the request is admitted, so a request that then fails, such as a 404 or a model outage, still counts. A Redis outage refuses every limited route with 503 until it answers again; `/health/ready` checks only the database.
```

**`docs/architecture.md`.** In the `create_service` paragraph, name Redis among the required settings and the limiter among the parts:

```markdown
`KNOWLEDGE_SERVICE_OIDC_ISSUER`, a model key, or `KNOWLEDGE_SERVICE_REDIS_URL`, sends every log line,
```

```markdown
database-backed stores, a `RedisRateLimiter` whose Redis calls give up
after half a second, and a readiness check that runs `SELECT 1` within
```

Add a paragraph just before the one that starts "`leases` holds short-lived, owned locks in Redis.":

```markdown
`rate_limits` holds how often one User may run one operation. Every
Operation has a `RateLimit` in `LIMITS`: a burst allowed at once, then one
more request each interval. `RedisRateLimiter` keeps one key per User and
Operation, built only from the verified User ID, and decides in one Lua
step with the same arithmetic as `decide` (GCRA), so two API processes
never both take the last request. The key expires when the allowance is
full again. `create_app` checks it in `permit`, after the role and before
the ID or body, on every route that changes something or spends money,
and in the chat completions adapter; reading routes are not limited. A
refused request answers 429 `rate_limited` with `Retry-After`; a Redis
that does not answer refuses it with 503, never lets it through.
```

**`docs/operations.md`.** In "Local Open WebUI", step 3 becomes:

```markdown
3. `make redis-up`, then `make api`: the API on `127.0.0.1:8000`. It
   keeps rate limits in Redis and refuses to start without it.
```

**`README.md`.** Match the new `make api` help line, and add `make redis-up` to the Open WebUI sequence:

```text
make api               Serve the API on 127.0.0.1:8000 against the demo database (needs redis-up)
```

```markdown
`make demo-db`, `make redis-up`, `make api`, then `make open-webui-up`, and finish the one-time
```

**Check:** `make docs-check` passes.

## Step 10 — Run the gates and break it on purpose

**No coding in this step** beyond temporary edits you undo. You run every check, then break the code in a few chosen places to prove the tests notice.

Run, in this order:

```text
.venv/bin/python -m pytest -q tests/test_rate_limits.py tests/test_app_rate_limits.py
make redis-up
make format && make lint && make typecheck
make test-unit
make test-integration
make docs-check
git diff --check
```

In the verified prototype: 4056 unit tests passed, and 991 integration tests passed with PostgreSQL, Redis, and Keycloak running.

Then break each line below, run the three new test files, see at least one test fail, and undo it. Run with `PYTHONDONTWRITEBYTECODE=1`, so a quick edit is never hidden by a stale `.pyc`.

| Break | Where | Expected to fail |
|---|---|---|
| `if full_at_ms is None:` instead of the far-future check | `decide` | `test_a_stored_time_beyond_a_full_burst_is_read_as_full` |
| drop `start > now + burst * interval + skew or` | `_DECIDE` | `test_a_planted_far_future_value_never_locks_a_user_out` |
| drop `+ skew` from that comparison | `_DECIDE` | `test_redis_decides_exactly_as_the_python_steps` |
| return the raw reply instead of `checked_reply(...)` | `RedisRateLimiter.check` | the reply tests |
| catch only `(redis.RedisError, OSError)` | `RedisRateLimiter.check` | the `ValueError` case |
| `int(...)` instead of `math.ceil(...)` | `rate_limited_refusal` | `test_retry_after_rounds_up_to_whole_seconds` |
| Questions `RateLimit(6, ...)` | `LIMITS` | `test_the_documented_limits_hold` |
| read the Question before `permit` | `admit` | `test_a_refused_body_is_never_read` |

All eight were caught in the prototype.

Then write the evidence file `docs/evidence/M09-T10-apply-identity-aware-rate-limits.md` in your own words. Include the commands and counts above, the deliberate breaks, and your answers to the reflection questions.

**Check:** every command exits 0, and each break makes a test fail.

## Completion checklist

- [ ] `rate_limits.py` exists. Every `Operation` has a limit, and Questions are 5 at once, then one every 6 seconds.
- [ ] The Redis decision is one Lua step. The integration tests show it decides exactly like `decide` and lets exactly one burst through 50 simultaneous requests.
- [ ] The key is built only from the Operation and the verified User ID. Headers, query parameters, and a second token change nothing.
- [ ] Every served non-`GET` route and chat completions check the allowance after the role and before the ID or body. `GET` routes do not.
- [ ] A refused request gets 429 `rate_limited` with `Retry-After` rounded up to whole seconds, in the native or OpenAI shape.
- [ ] A Redis that is down, slow, or answering nonsense gives 503 `dependency_unavailable` within about half a second, and nothing runs.
- [ ] `create_service` refuses to start without `KNOWLEDGE_SERVICE_REDIS_URL` and always passes a `RedisRateLimiter`. `make api` passes the local Redis URL.
- [ ] The threat model, architecture, operations, and README say what changed.
- [ ] Format, lint, types, unit tests, integration tests, docs check, and `git diff --check` pass.
- [ ] The eight deliberate breaks each made a test fail.
- [ ] The evidence file is written in your own words.

When you have code or an error to look at, share it and I will review it step by step.

## Reflection questions

1. Suppose alice's sixth Question is refused with `Retry-After: 6` and her script waits exactly 6 seconds. Why does it then succeed, and what would happen if the server rounded 5.001 seconds down to 5 instead of up to 6?
2. The allowance is used up when a request is let in, even if the request then fails with a model outage. Which is worse for this project: a User who loses some allowance to outages, or a script that sends broken requests that never count? Explain why.
3. When Redis is down, every limited route answers 503. Describe a situation where failing open (letting requests through) would be the better choice, and what would have to be true about cost or abuse for that.
4. Two API processes run with clocks 300 ms apart. Using Block 6, roughly how many extra Questions could a User get, and why is the one-minute `CLOCK_SKEW_MS` tolerance not a loophole?
5. What evidence would show this design is wrong? For example: what would you see in the logs or the 429 counts if the Question limit of 5 at once and one every 6 seconds blocked normal Open WebUI users, and what would you change first?
6. Which single test would you trust most to catch a future route that forgets the limit, and why?
