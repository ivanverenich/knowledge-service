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
