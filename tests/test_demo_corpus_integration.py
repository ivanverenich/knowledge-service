"""The Open WebUI demo corpus: loaded once, readable only as configured."""

import asyncio
import importlib.util
import shutil
from collections.abc import AsyncIterator, Coroutine
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import uuid4

import pytest
import sqlalchemy as sa
from pydantic import SecretStr

from fakes import FakeEmbeddingModel
from knowledge_service.access import Subject
from knowledge_service.database import DatabaseRuntime, create_database_runtime
from knowledge_service.embeddings.port import EmbeddingLimits, EmbeddingModelIdentity
from knowledge_service.identifiers import EmbeddingSpaceId
from knowledge_service.identity.context import group_id_for
from knowledge_service.persistence.access import load_readers
from knowledge_service.persistence.embeddings import insert_embedding_space
from knowledge_service.persistence.schema import chunk_embeddings, chunks, sources
from knowledge_service.settings import Settings

pytestmark = pytest.mark.integration

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/seed_demo_corpus.py"
ISSUER = "http://localhost:8180/realms/knowledge-service"
# Long enough for a whole demo Document in one Chunk.
LIMITS = EmbeddingLimits(max_inputs=16, max_input_tokens=2_000, max_batch_tokens=8_000)


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_demo_corpus", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
async def runtime(migrated_database: str) -> AsyncIterator[DatabaseRuntime]:
    runtime = create_database_runtime(
        Settings(database_url=SecretStr(migrated_database))
    )
    try:
        yield runtime
    finally:
        await runtime.dispose()


async def count(runtime: DatabaseRuntime, table: sa.Table) -> int:
    async with runtime.transaction() as connection:
        found = await connection.scalar(sa.select(sa.func.count()).select_from(table))
    return int(found or 0)


async def test_the_corpus_is_loaded_embedded_and_granted_as_configured(
    runtime: DatabaseRuntime,
) -> None:
    script = load_script()

    report = await script.seed(runtime, FakeEmbeddingModel(limits=LIMITS))

    assert report == [
        "public: 1 created",
        "engineering: 1 created",
        "vpn-access (all staff).md: published",
        "release-freeze.md: published",
    ]
    assert await count(runtime, chunk_embeddings) == await count(runtime, chunks)
    async with runtime.transaction() as connection:
        public_id, engineering_id = (
            source_id for source_id, _ in script.FOLDERS.values()
        )
        public = await load_readers(
            connection,
            source_id=public_id,
            external_ids=["vpn-access (all staff).md"],
        )
        engineering = await load_readers(
            connection, source_id=engineering_id, external_ids=["release-freeze.md"]
        )
    assert public == {"vpn-access (all staff).md": frozenset({Subject.public()})}
    assert engineering == {
        "release-freeze.md": frozenset(
            {Subject.group(group_id_for(ISSUER, "/engineering"))}
        )
    }


async def test_a_second_run_changes_nothing_and_sends_nothing(
    runtime: DatabaseRuntime,
) -> None:
    script = load_script()
    model = FakeEmbeddingModel(limits=LIMITS)
    await script.seed(runtime, model)
    sent = len(model.batches)

    report = await script.seed(runtime, model)

    assert report == [
        "public: 1 unchanged",
        "engineering: 1 unchanged",
        "vpn-access (all staff).md: unchanged",
        "release-freeze.md: unchanged",
    ]
    assert len(model.batches) == sent


async def test_a_database_searching_another_model_is_left_alone(
    runtime: DatabaseRuntime,
) -> None:
    script = load_script()
    async with runtime.transaction() as connection:
        await insert_embedding_space(
            connection,
            space_id=EmbeddingSpaceId(uuid4()),
            identity=EmbeddingModelIdentity(
                provider="other", model="other-embedding", dimensions=8
            ),
            is_current=True,
            created_at=datetime.now(UTC),
        )

    with pytest.raises(script.SeedRefused, match="another embedding model"):
        await script.seed(runtime, FakeEmbeddingModel(limits=LIMITS))

    assert await count(runtime, sources) == 0


async def test_a_space_that_is_not_current_is_refused_before_any_write(
    runtime: DatabaseRuntime,
) -> None:
    # This model's own space exists, but the search reads another one.
    script = load_script()
    model = FakeEmbeddingModel(limits=LIMITS)
    async with runtime.transaction() as connection:
        await insert_embedding_space(
            connection,
            space_id=EmbeddingSpaceId(uuid4()),
            identity=model.identity,
            is_current=False,
            created_at=datetime.now(UTC),
        )

    with pytest.raises(script.SeedRefused, match="not current"):
        await script.seed(runtime, model)

    assert await count(runtime, sources) == 0


async def test_a_moved_checkout_updates_the_sources_location(
    runtime: DatabaseRuntime, tmp_path: Path
) -> None:
    script = load_script()
    moved = tmp_path / "open-webui"
    shutil.copytree(script.DEMO, moved)
    await script.seed(runtime, FakeEmbeddingModel(limits=LIMITS))

    await script.seed(runtime, FakeEmbeddingModel(limits=LIMITS), moved)

    async with runtime.transaction() as connection:
        locations = set(await connection.scalars(sa.select(sources.c.location)))
    assert locations == {
        str(moved / "demo-corpus" / "public"),
        str(moved / "demo-corpus" / "engineering"),
    }


async def test_two_runs_at_once_end_in_a_loaded_corpus_or_a_clear_refusal(
    runtime: DatabaseRuntime,
) -> None:
    script = load_script()

    runs: list[Coroutine[Any, Any, list[str]]] = [
        script.seed(runtime, FakeEmbeddingModel(limits=LIMITS)) for _ in range(2)
    ]
    outcomes = await asyncio.gather(*runs, return_exceptions=True)

    failures = [o for o in outcomes if isinstance(o, BaseException)]
    assert all(isinstance(f, script.SeedRefused) for f in failures), failures
    assert len(failures) < 2
    assert await count(runtime, chunk_embeddings) == await count(runtime, chunks)
