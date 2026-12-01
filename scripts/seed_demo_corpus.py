"""Load the Open WebUI demo corpus into a local database and embed it.

    make demo-db

Two local Sources come from `deploy/open-webui/demo-corpus/`: `public/`,
readable by everyone, and `engineering/`, readable by the `/engineering`
group of the local Keycloak. Every available Document is then embedded
with the OpenAI model the service searches with, so a Question finds it.

It reads `KNOWLEDGE_SERVICE_DATABASE_URL` and
`KNOWLEDGE_SERVICE_MODEL_API_KEY`, and can run again: the Sources and the
Embedding Space are created once, unchanged Documents are skipped, and
only Chunks without a vector are sent to the model.
"""

import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import sqlalchemy as sa
from openai import AsyncOpenAI
from sqlalchemy.dialects.postgresql import insert

from knowledge_service.database import DatabaseRuntime, create_database_runtime
from knowledge_service.embeddings.openai_adapter import (
    OpenAIEmbeddingModel,
    OpenAIEmbeddingSettings,
)
from knowledge_service.embeddings.port import EmbeddingModel
from knowledge_service.embeddings.publication import (
    EmbeddingPublicationStatus,
    publish_document_embeddings,
)
from knowledge_service.identifiers import EmbeddingSpaceId, SourceId
from knowledge_service.ingestion.directory_source import DirectorySource
from knowledge_service.ingestion.sources import (
    SourceAccess,
    SynchronizationSuperseded,
)
from knowledge_service.ingestion.synchronization import synchronize_source
from knowledge_service.persistence.documents import load_available_documents
from knowledge_service.persistence.embeddings import (
    insert_embedding_space,
    load_current_embedding_space_id,
    load_embedding_space_id,
)
from knowledge_service.persistence.schema import embedding_spaces, sources
from knowledge_service.settings import Settings
from knowledge_service.worker.handlers import load_principal_directory

DEMO = Path(__file__).resolve().parents[1] / "deploy/open-webui"
# Fixed IDs, so a second run finds the Sources the first one made.
FOLDERS = {
    "public": (
        SourceId(UUID("6d0a6f1e-8b1c-4c55-9d1a-0b5e3c7a1001")),
        SourceAccess(public=True),
    ),
    "engineering": (
        SourceId(UUID("6d0a6f1e-8b1c-4c55-9d1a-0b5e3c7a1002")),
        SourceAccess(public=False, principals=("group:engineering",)),
    ),
}
EMBEDDING_CONCURRENCY = 2
EMBEDDING_TIMEOUT_SECONDS = 60.0


class SeedRefused(Exception):
    """The database cannot hold the demo corpus as it is."""


async def seed(
    runtime: DatabaseRuntime, model: EmbeddingModel, demo: Path = DEMO
) -> list[str]:
    """Register, synchronize, and embed the demo corpus; one line per step."""
    now = datetime.now(UTC)
    report: list[str] = []
    async with runtime.transaction() as connection:
        # One writer at a time decides whether a current space exists.
        await connection.execute(
            sa.text("LOCK TABLE embedding_spaces IN SHARE ROW EXCLUSIVE MODE")
        )
        # Decided before any write: the search reads only the current space,
        # so vectors of any other space would never be found.
        current = await load_current_embedding_space_id(connection, model.identity)
        if current is None:
            if await connection.scalar(
                sa.select(sa.exists().where(embedding_spaces.c.is_current))
            ):
                raise SeedRefused("another embedding model is current")
            if await load_embedding_space_id(connection, model.identity) is not None:
                raise SeedRefused("this model's embedding space is not current")
            await insert_embedding_space(
                connection,
                space_id=EmbeddingSpaceId(uuid4()),
                identity=model.identity,
                is_current=True,
                created_at=now,
            )
        for folder, (source_id, _) in FOLDERS.items():
            await connection.execute(
                insert(sources)
                .values(
                    source_id=source_id.value,
                    kind="local_directory",
                    location=str(demo / "demo-corpus" / folder),
                    display_name=f"Demo corpus: {folder}",
                    enabled=True,
                    created_at=now,
                    updated_at=now,
                )
                # The checkout may have moved since the first run.
                .on_conflict_do_update(
                    index_elements=["source_id"],
                    set_={"location": str(demo / "demo-corpus" / folder)},
                )
            )
    directory = load_principal_directory(demo / "principal-directory.json")
    for folder, (source_id, access) in FOLDERS.items():
        try:
            summary = await synchronize_source(
                runtime,
                DirectorySource(demo / "demo-corpus" / folder, access=access),
                source_id=source_id,
                observed_at=now,
                principal_directory=directory,
            )
        except SynchronizationSuperseded:
            raise SeedRefused(
                f"another run is synchronizing {folder}/; run this again"
            ) from None
        if summary.quarantined or summary.unresolved:
            raise SeedRefused(f"{folder}/ could not be ingested completely")
        changes = sorted(f"{n} {change}" for change, n in summary.changes.items())
        report.append(f"{folder}: {', '.join(changes)}")
    async with runtime.transaction() as connection:
        documents = [
            document
            for source_id, _ in FOLDERS.values()
            for document in await load_available_documents(
                connection, source_id=source_id
            )
        ]
    for document in documents:
        publication = await publish_document_embeddings(
            runtime,
            model,
            document_id=document.document_id,
            concurrency=EMBEDDING_CONCURRENCY,
            request_id=uuid4(),
            timeout_seconds=EMBEDDING_TIMEOUT_SECONDS,
            now=datetime.now(UTC),
        )
        if publication.status not in (
            EmbeddingPublicationStatus.PUBLISHED,
            EmbeddingPublicationStatus.UNCHANGED,
        ):
            raise SeedRefused(f"{document.provenance.external_id} was not embedded")
        report.append(f"{document.provenance.external_id}: {publication.status}")
    return report


async def main() -> int:
    settings = Settings()
    if settings.model_api_key is None:
        sys.stderr.write("KNOWLEDGE_SERVICE_MODEL_API_KEY is required\n")
        return 1
    runtime = create_database_runtime(settings)
    try:
        async with AsyncOpenAI(
            api_key=settings.model_api_key.get_secret_value()
        ) as client:
            model = OpenAIEmbeddingModel(client, OpenAIEmbeddingSettings())
            report = await seed(runtime, model)
    except SeedRefused as refused:
        sys.stderr.write(f"demo corpus not loaded: {refused}\n")
        return 1
    finally:
        await runtime.dispose()
    sys.stdout.write("".join(f"{line}\n" for line in report))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
