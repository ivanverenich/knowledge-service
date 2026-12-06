"""Check the private Confluence export against its manifest, then ingest it.

    make eval-corpus             # check, then ingest into the evaluation database
    make eval-corpus-manifest    # (re)write the committed manifest on purpose

The export is read from `datasets/private/confluence/`, the access file and
manifest from `datasets/confluence/`, the add-on from
`datasets/confluence-addon/`. An export that differs from the committed
manifest is refused before anything is written, naming the first Document
that differs. Ingesting reads `KNOWLEDGE_SERVICE_DATABASE_URL`, embeds
nothing, and calls no model. Output is page IDs, corpus paths, and counts.
"""

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

from knowledge_service.database import create_database_runtime
from knowledge_service.evaluation_corpus import (
    InvalidExport,
    build_manifest,
    check_export,
    load_access,
    manifest_text,
    read_export,
    select_documents,
)
from knowledge_service.evaluation_corpus_import import ImportRefused, import_corpus
from knowledge_service.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "datasets/private/confluence"
ACCESS = ROOT / "datasets/confluence/access.json"
MANIFEST = ROOT / "datasets/confluence/manifest.json"
ADDON = ROOT / "datasets/confluence-addon"


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-manifest", action="store_true")
    arguments = parser.parse_args(argv)
    try:
        pages = read_export(EXPORT)
        access = load_access(ACCESS)
        expected = build_manifest(pages, access, ADDON)
        if arguments.write_manifest:
            MANIFEST.write_text(manifest_text(expected), encoding="utf-8")
            sys.stdout.write(
                f"manifest written: {len(expected['documents'])} Documents,"
                f" {len(expected['excluded'])} excluded,"
                f" {len(expected['addon'])} add-on pages\n"
            )
            return 0
        check_export(expected, MANIFEST)
        selected, _ = select_documents(pages, access)
    except InvalidExport as error:
        sys.stderr.write(f"import refused: {type(error).__name__}: {error}\n")
        return 1
    runtime = create_database_runtime(Settings())
    try:
        report = await import_corpus(
            runtime,
            selected,
            access=access,
            addon=ADDON,
            observed_at=datetime.now(UTC),
        )
    except ImportRefused as error:
        sys.stderr.write(f"import refused: {error}\n")
        return 1
    finally:
        await runtime.dispose()
    for count in report.documents:
        sys.stdout.write(
            f"{count.document} chunks={count.chunks} tables={count.tables}\n"
        )
    sys.stdout.write(
        f"total: {len(report.documents)} Documents, {report.chunks} Chunks,"
        f" {report.tables} tables\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
