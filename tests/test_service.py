"""The composition root: it refuses half a configuration and wires real parts."""

import base64
import json
import logging
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from knowledge_service import service
from knowledge_service.rate_limits import RedisRateLimiter
from knowledge_service.service import (
    SERVER_LOGGERS,
    ServiceConfigurationError,
    create_service,
)
from knowledge_service.settings import Settings
from knowledge_service.telemetry import TelemetryHandler, remove_telemetry

# Port 1 on the loopback: nothing listens, so every connection fails at once.
UNREACHABLE_DATABASE = "postgresql+psycopg://nobody:nothing@127.0.0.1:1/none"
UNREACHABLE_ISSUER = "http://127.0.0.1:1/realms/none"
UNREACHABLE_REDIS = "redis://127.0.0.1:1/0"


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    """`create_service` changes process-wide logging; put it back."""
    saved = {
        name: (logging.getLogger(name).handlers[:], logging.getLogger(name).propagate)
        for name in SERVER_LOGGERS
    }
    yield
    for handler in list(logging.getLogger().handlers):
        if isinstance(handler, TelemetryHandler):
            remove_telemetry(handler)
    for name, (handlers, propagate) in saved.items():
        logging.getLogger(name).handlers[:] = handlers
        logging.getLogger(name).propagate = propagate


def settings(**changes: Any) -> Settings:
    values: dict[str, Any] = {
        "database_url": SecretStr(UNREACHABLE_DATABASE),
        "model_api_key": SecretStr("not-a-real-key"),
        "oidc_issuer": UNREACHABLE_ISSUER,
        "redis_url": SecretStr(UNREACHABLE_REDIS),
        "database_connect_timeout_seconds": 1,
    }
    values.update(changes)
    return Settings(**values)


def unsigned_token() -> str:
    """A token that asks for RS256 and a key, so the verifier must fetch keys."""

    def part(value: dict[str, object]) -> str:
        raw = json.dumps(value).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return ".".join(
        [part({"alg": "RS256", "kid": "any", "typ": "JWT"}), part({}), "c2ln"]
    )


async def get(app: FastAPI, path: str, **headers: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(path, headers=headers)


def test_the_service_refuses_to_start_without_an_issuer() -> None:
    with pytest.raises(ServiceConfigurationError, match="OIDC_ISSUER"):
        create_service(settings(oidc_issuer=None))


def test_the_service_refuses_to_start_without_a_model_key() -> None:
    with pytest.raises(ServiceConfigurationError, match="MODEL_API_KEY"):
        create_service(settings(model_api_key=None))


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


async def test_a_request_without_a_token_is_refused_not_unavailable() -> None:
    # `create_app()` alone answers 503: no authenticator. 401 means the
    # service wired one.
    response = await get(create_service(settings()), "/openai/v1/models")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_a_token_is_checked_against_the_configured_issuer() -> None:
    # The verifier has to fetch the issuer's keys; the issuer is down, so
    # the answer is "try again later", never a caller made up without them.
    response = await get(
        create_service(settings()),
        "/openai/v1/models",
        Authorization=f"Bearer {unsigned_token()}",
    )

    assert response.status_code == 503
    assert "data" not in response.json()


async def test_readiness_reports_a_database_that_does_not_answer() -> None:
    response = await get(create_service(settings()), "/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


def test_the_servers_own_log_lines_go_through_telemetry() -> None:
    access = logging.getLogger("uvicorn.access")
    access.addHandler(logging.StreamHandler())
    access.propagate = False

    create_service(settings())

    assert access.handlers == []
    assert access.propagate
    assert any(isinstance(h, TelemetryHandler) for h in logging.getLogger().handlers)


def test_a_server_logger_silenced_on_purpose_stays_silent() -> None:
    # `uvicorn --no-access-log` leaves the access logger with no handlers
    # and no propagation; re-routing it would turn the access log back on.
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False

    create_service(settings())

    assert not access.hasHandlers()
