"""The running service: the HTTP application built from configuration.

`create_service` is the composition root. It is the only code that picks
the real implementations: the OIDC verifier, PostgreSQL, the OpenAI
answer and embedding models. Everything else receives them through
`create_app`. Serve it with
`uvicorn --factory knowledge_service.service:create_service`.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator

import httpx
import sqlalchemy as sa
from fastapi import FastAPI
from openai import AsyncOpenAI

from knowledge_service.answering.abstention import AbstentionPolicy
from knowledge_service.answering.audit_trail import DatabaseAuditTrail
from knowledge_service.answering.conversation_store import DatabaseConversationStore
from knowledge_service.answering.current_citations import CurrentCitations
from knowledge_service.answering.feedback_store import DatabaseAnswerFeedback
from knowledge_service.answering.openai_answering import (
    AnswerSettings,
    OpenAIAnswerModel,
)
from knowledge_service.answering.streaming import AnswerStreamer, PolicyFinisher
from knowledge_service.answering.support import ModelSupportJudge
from knowledge_service.answering.vector_evidence import VectorEvidenceSource
from knowledge_service.app import create_app
from knowledge_service.database import DatabaseRuntime, create_database_runtime
from knowledge_service.embeddings.openai_adapter import (
    OpenAIEmbeddingModel,
    OpenAIEmbeddingSettings,
)
from knowledge_service.identity.context import Authenticator, ContextPolicy
from knowledge_service.identity.oidc import OidcVerifier
from knowledge_service.job_decisions import DatabaseJobDecisions
from knowledge_service.job_reporting import DatabaseJobReports
from knowledge_service.leases import lease_client
from knowledge_service.rate_limits import RedisRateLimiter
from knowledge_service.settings import Settings
from knowledge_service.source_administration import DatabaseSourceAdministration
from knowledge_service.synchronization_administration import (
    DatabaseSynchronizations,
)
from knowledge_service.telemetry import configure_telemetry

logger = logging.getLogger(__name__)

# Every claim of an Answer must be supported by its cited Evidence.
ANSWER_POLICY = AbstentionPolicy(
    reranker=None, min_top_score=None, min_supported_share=1.0
)
READINESS_TIMEOUT_SECONDS = 2.0
# A rate limit is checked before each costly request, so a Redis that hangs
# must refuse quickly rather than hold the request for seconds.
RATE_LIMIT_TIMEOUT_SECONDS = 0.5
# uvicorn's loggers keep their own handlers and do not propagate, so their
# lines would skip the telemetry filter.
SERVER_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


class ServiceConfigurationError(RuntimeError):
    """The service cannot start with this configuration."""


def create_service(settings: Settings | None = None) -> FastAPI:
    """The application with its real dependencies, closed on shutdown.

    Nothing here connects yet: the database pool, the HTTP client, and the
    OpenAI client open their connections on first use, so the process
    starts even while a dependency is down, and `/health/ready` says so.
    """
    settings = settings or Settings()
    configure_telemetry(settings)
    for name in SERVER_LOGGERS:
        server_logger = logging.getLogger(name)
        # Silenced on purpose, as `--no-access-log` does: keep it silent.
        if not server_logger.handlers and not server_logger.propagate:
            continue
        server_logger.handlers.clear()
        server_logger.propagate = True
    if settings.oidc_issuer is None:
        raise ServiceConfigurationError("KNOWLEDGE_SERVICE_OIDC_ISSUER is required")
    if settings.model_api_key is None:
        raise ServiceConfigurationError("KNOWLEDGE_SERVICE_MODEL_API_KEY is required")
    if settings.redis_url is None:
        raise ServiceConfigurationError("KNOWLEDGE_SERVICE_REDIS_URL is required")
    runtime = create_database_runtime(settings)
    identity_http = httpx.AsyncClient(trust_env=False)
    openai = AsyncOpenAI(api_key=settings.model_api_key.get_secret_value())
    limits_redis = lease_client(
        settings.redis_url.get_secret_value(),
        connect_timeout_seconds=RATE_LIMIT_TIMEOUT_SECONDS,
        socket_timeout_seconds=RATE_LIMIT_TIMEOUT_SECONDS,
    )
    answer_settings = AnswerSettings()
    embedding_settings = OpenAIEmbeddingSettings()
    answer_model = OpenAIAnswerModel(openai, answer_settings)

    streamer = AnswerStreamer(
        VectorEvidenceSource(
            runtime,
            OpenAIEmbeddingModel(openai, embedding_settings),
            embed_timeout_seconds=embedding_settings.embedding_timeout_seconds,
        ),
        answer_model,
        PolicyFinisher(
            ModelSupportJudge(answer_model),
            ANSWER_POLICY,
            timeout_seconds=answer_settings.timeout_seconds,
        ),
        ANSWER_POLICY,
        answer_settings.budget,
        citations=CurrentCitations(runtime),
        audit=DatabaseAuditTrail(runtime),
        timeout_seconds=answer_settings.timeout_seconds,
    )
    authenticator = Authenticator(
        OidcVerifier(settings.oidc_issuer, settings.oidc_audience, identity_http),
        ContextPolicy(trusted_clients=settings.oidc_trusted_clients),
    )
    app = create_app(
        readiness_check=lambda: database_ready(runtime),
        streamer=streamer,
        authenticator=authenticator,
        conversations=DatabaseConversationStore(runtime),
        feedback=DatabaseAnswerFeedback(runtime),
        job_reports=DatabaseJobReports(runtime),
        job_decisions=DatabaseJobDecisions(runtime),
        sources=DatabaseSourceAdministration(runtime),
        synchronizations=DatabaseSynchronizations(runtime),
        compatible_model=settings.compatible_model(),
        rate_limiter=RedisRateLimiter(limits_redis),
    )

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            await openai.close()
            await limits_redis.aclose()
            await identity_http.aclose()
            await runtime.dispose()

    app.router.lifespan_context = lifespan
    return app


async def database_ready(runtime: DatabaseRuntime) -> bool:
    """Whether PostgreSQL answers a trivial query within two seconds."""
    try:
        async with asyncio.timeout(READINESS_TIMEOUT_SECONDS):
            async with runtime.transaction() as connection:
                await connection.execute(sa.text("SELECT 1"))
    except Exception as error:
        logger.warning("database not ready: %s", type(error).__name__)
        return False
    return True
