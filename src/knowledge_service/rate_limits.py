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
