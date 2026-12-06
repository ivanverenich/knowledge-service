"""Ingest the evaluation corpus into a database through the normal pipeline.

The selected Confluence Documents and the synthetic add-on go through
`synchronize_source`, like any Source: normalized, chunked, fingerprinted,
and granted to their readers. Nothing here is embedded, so the import calls
no model and costs nothing; a run that needs vectors embeds afterwards.

The Confluence Source is stored with kind `confluence` and no adapter reads
it, so a worker asked to synchronize it fails as misconfigured instead of
reading the raw export, front matter and all. Each add-on folder is a local
directory Source, readable by everyone (`public/`) or by its folder's group.

The report holds counts and corpus paths only, never a title or text.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid5

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from knowledge_service.database import DatabaseRuntime
from knowledge_service.evaluation_corpus import (
    CorpusAccess,
    CorpusDocument,
    ExportSource,
    addon_files,
)
from knowledge_service.identifiers import SourceId
from knowledge_service.ingestion.directory_source import DirectorySource
from knowledge_service.ingestion.parsers.markdown_parser import parse_markdown
from knowledge_service.ingestion.parsers.structure import BlockKind
from knowledge_service.ingestion.sources import SourceAccess, SourcePort
from knowledge_service.ingestion.synchronization import synchronize_source
from knowledge_service.persistence.schema import chunks, documents, sources

# Fixed IDs, so a second import finds the Sources the first one made.
CONFLUENCE_SOURCE = SourceId(UUID("0c6f3a52-6f0e-4b8e-9a51-7d2b10e0a001"))
_ADDON_NAMESPACE = UUID("0c6f3a52-6f0e-4b8e-9a51-7d2b10e0a0ff")


class ImportRefused(Exception):
    """The corpus could not be ingested completely."""


@dataclass(frozen=True, slots=True)
class DocumentCount:
    """What one Document became: its corpus path, Chunks, and tables."""

    document: str
    chunks: int
    tables: int


@dataclass(frozen=True, slots=True)
class ImportReport:
    """The counts of one import, safe to print."""

    documents: tuple[DocumentCount, ...]

    @property
    def chunks(self) -> int:
        return sum(count.chunks for count in self.documents)

    @property
    def tables(self) -> int:
        return sum(count.tables for count in self.documents)


def addon_source_id(folder: str) -> SourceId:
    """The fixed Source ID of one add-on folder."""
    return SourceId(uuid5(_ADDON_NAMESPACE, folder))


async def import_corpus(
    runtime: DatabaseRuntime,
    selected: Sequence[CorpusDocument],
    *,
    access: CorpusAccess,
    addon: Path,
    observed_at: datetime,
) -> ImportReport:
    """Synchronize the Documents and the add-on, then count what landed."""
    folders = sorted({path.split("/")[0] for path, _ in addon_files(addon)})
    plan: list[tuple[SourceId, str, str, str, SourcePort]] = [
        (
            CONFLUENCE_SOURCE,
            "confluence",
            "private-export",
            "Evaluation corpus: Confluence",
            ExportSource(selected),
        )
    ]
    for folder in folders:
        folder_access = (
            SourceAccess(public=True)
            if folder == "public"
            else SourceAccess(public=False, principals=(f"group:{folder}",))
        )
        plan.append(
            (
                addon_source_id(folder),
                "local_directory",
                str((addon / folder).resolve()),
                f"Evaluation corpus: add-on {folder}",
                DirectorySource(addon / folder, access=folder_access),
            )
        )
    async with runtime.transaction() as connection:
        for source_id, kind, location, name, _ in plan:
            await connection.execute(
                insert(sources)
                .values(
                    source_id=source_id.value,
                    kind=kind,
                    location=location,
                    display_name=name,
                    enabled=True,
                    created_at=observed_at,
                    updated_at=observed_at,
                )
                .on_conflict_do_update(
                    index_elements=["source_id"], set_={"location": location}
                )
            )
    directory = access.principal_directory()
    for source_id, _, _, name, port in plan:
        summary = await synchronize_source(
            runtime,
            port,
            source_id=source_id,
            observed_at=observed_at,
            principal_directory=directory,
        )
        if summary.quarantined or summary.unresolved:
            raise ImportRefused(f"{name} could not be ingested completely")
    return await _report(runtime, selected, addon, folders)


async def _report(
    runtime: DatabaseRuntime,
    selected: Sequence[CorpusDocument],
    addon: Path,
    folders: Sequence[str],
) -> ImportReport:
    paths = {(CONFLUENCE_SOURCE.value, d.page.page_id): d.document for d in selected}
    tables = {d.document: _tables(d.page.text) for d in selected}
    for path, content in addon_files(addon):
        folder, _, name = path.partition("/")
        paths[(addon_source_id(folder).value, name)] = f"addon/{path}"
        tables[f"addon/{path}"] = _tables(content.decode())
    source_ids = [CONFLUENCE_SOURCE.value] + [
        addon_source_id(folder).value for folder in folders
    ]
    query = (
        sa.select(
            documents.c.source_id,
            documents.c.external_id,
            sa.func.count(chunks.c.chunk_id).label("chunks"),
        )
        .select_from(documents)
        .outerjoin(
            chunks,
            sa.and_(
                chunks.c.document_id == documents.c.document_id,
                chunks.c.content_version == documents.c.content_version,
            ),
        )
        .where(
            documents.c.source_id.in_(source_ids),
            documents.c.availability == "available",
        )
        .group_by(documents.c.source_id, documents.c.external_id)
    )
    async with runtime.transaction() as connection:
        rows = (await connection.execute(query)).all()
    counted = {
        paths[(row.source_id, row.external_id)]: int(row.chunks)
        for row in rows
        if (row.source_id, row.external_id) in paths
    }
    if missing := sorted(set(paths.values()) - counted.keys()):
        raise ImportRefused(f"{len(missing)} Documents are not available")
    return ImportReport(
        documents=tuple(
            DocumentCount(document=path, chunks=counted[path], tables=tables[path])
            for path in sorted(counted)
        )
    )


def _tables(text: str) -> int:
    return sum(
        1 for block in parse_markdown(text).blocks if block.kind is BlockKind.TABLE
    )
