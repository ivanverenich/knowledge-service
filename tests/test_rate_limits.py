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
