"""Rebuild the public Kubernetes corpus from its committed manifest.

    make public-corpus             # download what is missing, verify everything
    make public-corpus-manifest    # (re)write the manifest from the selection

The selection and the manifest live in `datasets/public-corpus/`; the files
go to the Git-ignored `datasets/external/public-corpus/`. A file is kept only
when its size and SHA-256 equal the manifest's. Each run makes at most one
request per pinned file to raw.githubusercontent.com and costs nothing.
Output is Document IDs and counts.
"""

import argparse
import asyncio
import sys
from pathlib import Path

import httpx

from knowledge_service.evaluation_public_corpus import (
    FetchFailed,
    InvalidPublicCorpus,
    build_manifest,
    fetch_snapshot,
    load_manifest,
    load_selection,
    manifest_text,
)

ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / "datasets/public-corpus/selection.json"
MANIFEST = ROOT / "datasets/public-corpus/manifest.json"
SNAPSHOT = ROOT / "datasets/external/public-corpus"


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-manifest", action="store_true")
    arguments = parser.parse_args(argv)
    try:
        async with httpx.AsyncClient() as client:
            if arguments.write_manifest:
                manifest = await build_manifest(load_selection(SELECTION), client)
                MANIFEST.write_text(manifest_text(manifest), encoding="utf-8")
                sys.stdout.write(
                    f"manifest written: {len(manifest['documents'])} Documents\n"
                )
                return 0
            pinned = load_manifest(MANIFEST)
            report = await fetch_snapshot(pinned, SNAPSHOT, client)
    except (InvalidPublicCorpus, FetchFailed) as error:
        sys.stderr.write(f"fetch refused: {type(error).__name__}: {error}\n")
        return 1
    sys.stdout.write(
        f"snapshot verified: {len(pinned.documents)} Documents,"
        f" {report.downloaded} downloaded, {report.reused} already present\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
