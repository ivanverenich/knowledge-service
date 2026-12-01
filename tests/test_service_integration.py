"""The running service with the local Keycloak and PostgreSQL.

What Open WebUI does first, without a browser or a paid call: a demo user
logs in through Keycloak, and the service built by `create_service`
verifies that token against Keycloak's real keys and lists the model. The
tests skip themselves without Keycloak or the test database.
"""

import logging
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from keycloak_flow import ISSUER, SECRETS, local_secrets, log_in
from knowledge_service.compatibility.models import DEFAULT_MODEL_ID
from knowledge_service.service import create_service
from knowledge_service.settings import Settings
from knowledge_service.telemetry import TelemetryHandler, remove_telemetry

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    yield
    for handler in list(logging.getLogger().handlers):
        if isinstance(handler, TelemetryHandler):
            remove_telemetry(handler)


@pytest.fixture
async def keycloak() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(timeout=10) as client:
        try:
            found = await client.get(f"{ISSUER}/.well-known/openid-configuration")
        except httpx.TransportError:
            pytest.skip("no local Keycloak: run `make keycloak-up`")
        if not SECRETS.exists():
            pytest.skip("no local Keycloak secrets: run `make keycloak-up`")
        assert found.status_code == 200, "Keycloak answers, but without the realm"
        yield client


@pytest.fixture
async def service(migrated_database: str) -> AsyncIterator[FastAPI]:
    app = create_service(
        Settings(
            database_url=SecretStr(migrated_database),
            model_api_key=SecretStr("not-a-real-key"),
            oidc_issuer=ISSUER,
        )
    )
    async with app.router.lifespan_context(app):
        yield app


async def token_of(keycloak: httpx.AsyncClient, user: str) -> str:
    secrets = local_secrets()
    tokens = await log_in(
        keycloak,
        user,
        secrets[f"KS_{user.upper()}_PASSWORD"],
        client_secret=secrets["KS_OPEN_WEBUI_CLIENT_SECRET"],
    )
    return tokens.access_token


async def get(app: FastAPI, path: str, **headers: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(path, headers=headers)


@pytest.mark.parametrize("user", ["alice", "bob", "carol"])
async def test_a_demo_users_token_lists_the_knowledge_base(
    keycloak: httpx.AsyncClient, service: FastAPI, user: str
) -> None:
    token = await token_of(keycloak, user)

    response = await get(service, "/openai/v1/models", Authorization=f"Bearer {token}")

    assert response.status_code == 200
    assert [model["id"] for model in response.json()["data"]] == [DEFAULT_MODEL_ID]


async def test_a_changed_token_is_refused(
    keycloak: httpx.AsyncClient, service: FastAPI
) -> None:
    token = await token_of(keycloak, "alice")
    header, payload, signature = token.split(".")
    flipped = signature[:-2] + ("AA" if signature[-2:] != "AA" else "BB")

    response = await get(
        service,
        "/openai/v1/models",
        Authorization=f"Bearer {header}.{payload}.{flipped}",
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_the_service_is_ready_with_its_database(service: FastAPI) -> None:
    response = await get(service, "/health/ready")

    assert response.json() == {"status": "ready"}
