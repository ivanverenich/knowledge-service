"""The corpus import on real PostgreSQL, with an invented export (M10-T02)."""
# ruff: noqa: RUF001

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from pydantic import SecretStr

from knowledge_service.database import DatabaseRuntime, create_database_runtime
from knowledge_service.evaluation_corpus import (
    CorpusAccess,
    read_export,
    select_documents,
)
from knowledge_service.evaluation_corpus_import import (
    CONFLUENCE_SOURCE,
    import_corpus,
)
from knowledge_service.evaluation_datasets import Reader
from knowledge_service.persistence.schema import access_grants, chunks, documents
from knowledge_service.retrieval.lexical_search import search_lexical_chunks
from knowledge_service.settings import Settings

pytestmark = pytest.mark.integration

ISSUER = "http://localhost:8180/realms/knowledge-service"
ACCESS = CorpusAccess(issuer=ISSUER, sections={"20": "payments", "30": "loans"})
OBSERVED_AT = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
MIXED = "doc" + chr(0x0421) + "ontract"
TABLE = (
    "<table>\n"
    "<tr><th>Рахунок</th><th>Валюта</th></tr>\n"
    '<tr><td rowspan="2">3121</td><td>EUR</td></tr>\n'
    "<tr><td>USD</td></tr>\n"
    "</table>\n"
)


def _page(directory: Path, page_id: str, parent: str | None, body: str) -> None:
    fields: dict[str, object] = {
        "title": f"Сторінка {page_id}",
        "source_url": f"https://wiki.example/pages/{page_id}",
        "page_id": page_id,
        "page_version": "1",
        "exported_at": "2026-12-03T11:01:05.203Z",
        "language": "uk",
        "parent_page_id": parent,
        "breadcrumbs": [],
    }
    lines = "".join(f"{key}: {json.dumps(value)}\n" for key, value in fields.items())
    (directory / f"page-{page_id}.md").write_text(f"---\n{lines}---\n\n{body}")


@pytest.fixture
async def runtime(migrated_database: str) -> AsyncIterator[DatabaseRuntime]:
    runtime = create_database_runtime(
        Settings(database_url=SecretStr(migrated_database))
    )
    try:
        yield runtime
    finally:
        await runtime.dispose()


@pytest.fixture
def corpus(tmp_path: Path) -> tuple[Path, Path]:
    export = tmp_path / "confluence"
    export.mkdir()
    _page(export, "10", None, "<!-- container -->\n")
    _page(export, "20", "10", "<!-- section -->\n")
    _page(export, "21", "20", f"# Проведення\n\nПоле {MIXED}.\n\n{TABLE}")
    _page(export, "30", "10", "# Позика\n\nУмови позики для працівників.\n")
    addon = tmp_path / "addon"
    (addon / "public").mkdir(parents=True)
    (addon / "loans").mkdir()
    (addon / "public/twin.md").write_text("# Ліміт\n\nЗагальний ліміт 50 000.\n")
    (addon / "loans/twin.md").write_text("# Ліміт\n\nЗакритий ліміт 750 000.\n")
    return export, addon


async def test_the_corpus_lands_with_one_group_per_document(
    runtime: DatabaseRuntime, corpus: tuple[Path, Path]
) -> None:
    export, addon = corpus
    selected, _ = select_documents(read_export(export), ACCESS)

    report = await import_corpus(
        runtime, selected, access=ACCESS, addon=addon, observed_at=OBSERVED_AT
    )

    counts = {c.document: (c.chunks > 0, c.tables) for c in report.documents}
    assert counts == {
        "confluence/21": (True, 1),
        "confluence/30": (True, 0),
        "addon/loans/twin.md": (True, 0),
        "addon/public/twin.md": (True, 0),
    }
    async with runtime.transaction() as connection:
        grants = (
            await connection.execute(
                sa.select(
                    documents.c.external_id,
                    sa.func.count(access_grants.c.grant_id),
                )
                .join(access_grants)
                .where(documents.c.source_id == CONFLUENCE_SOURCE.value)
                .group_by(documents.c.external_id)
            )
        ).all()
        stored = await connection.scalar(
            sa.select(sa.func.string_agg(chunks.c.text, "\n"))
            .join(documents)
            .where(documents.c.external_id == "21")
        )
    assert sorted(grants) == [("21", 1), ("30", 1)]
    assert stored is not None
    assert MIXED in stored
    assert "wiki.example" not in stored


async def test_a_second_import_changes_nothing(
    runtime: DatabaseRuntime, corpus: tuple[Path, Path]
) -> None:
    export, addon = corpus
    selected, _ = select_documents(read_export(export), ACCESS)
    first = await import_corpus(
        runtime, selected, access=ACCESS, addon=addon, observed_at=OBSERVED_AT
    )

    second = await import_corpus(
        runtime,
        selected,
        access=ACCESS,
        addon=addon,
        observed_at=OBSERVED_AT + timedelta(minutes=1),
    )

    assert second == first


async def test_a_table_value_is_found_with_its_header_by_its_group_only(
    runtime: DatabaseRuntime, corpus: tuple[Path, Path]
) -> None:
    export, addon = corpus
    selected, _ = select_documents(read_export(export), ACCESS)
    await import_corpus(
        runtime, selected, access=ACCESS, addon=addon, observed_at=OBSERVED_AT
    )
    payments = Reader("alice", frozenset({"/payments"})).authorization_context(ISSUER)
    loans = Reader("bob", frozenset({"/loans"})).authorization_context(ISSUER)

    async with runtime.transaction() as connection:
        found = await search_lexical_chunks(
            connection, text="Рахунок 3121 USD", context=payments, limit=5
        )
        hidden = await search_lexical_chunks(
            connection, text="Рахунок 3121 USD", context=loans, limit=5
        )

    assert [c.external_id for c in found.candidates] == ["21"]
    assert "Рахунок: 3121 · Валюта: USD" in found.candidates[0].text
    assert hidden.candidates == ()
