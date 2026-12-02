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
