"""Checks on the learner's private Confluence export (M10-T02).

They run only where `datasets/private/confluence/` exists, so they skip in
CI and in a fresh clone. Failures print page IDs and counts, never text.
"""

import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

from knowledge_service.evaluation_corpus import (
    CorpusDocument,
    ExportedPage,
    build_manifest,
    check_export,
    fold,
    load_access,
    read_export,
    select_documents,
    shingles,
    visible_text,
)
from knowledge_service.ingestion.chunking import chunk_by_structure
from knowledge_service.ingestion.parsers.markdown_parser import parse_markdown
from knowledge_service.ingestion.parsers.structure import BlockKind

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "datasets/private/confluence"
CORPUS = ROOT / "datasets/confluence"
ADDON = ROOT / "datasets/confluence-addon"
TITLE_WORDS = 3
_WORD = re.compile(r"[^\W_]+")
# The Cyrillic block, U+0400 to U+04FF.
_CYRILLIC_FIRST, _CYRILLIC_LAST = chr(0x0400), chr(0x04FF)

pytestmark = pytest.mark.skipif(
    not EXPORT.is_dir(), reason="the private Confluence export is not here"
)


@pytest.fixture(scope="module")
def pages() -> tuple[ExportedPage, ...]:
    return read_export(EXPORT)


@pytest.fixture(scope="module")
def documents(pages: tuple[ExportedPage, ...]) -> tuple[CorpusDocument, ...]:
    return select_documents(pages, load_access(CORPUS / "access.json"))[0]


def test_the_committed_manifest_pins_this_export(
    pages: tuple[ExportedPage, ...],
) -> None:
    expected = build_manifest(pages, load_access(CORPUS / "access.json"), ADDON)

    check_export(expected, CORPUS / "manifest.json")


def test_no_committed_file_quotes_a_private_page(
    pages: tuple[ExportedPage, ...],
) -> None:
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not installed")
    listed = subprocess.run(  # noqa: S603
        [git, "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout.split(b"\0")
    private: set[tuple[str, ...]] = set()
    names: set[str] = set()
    for page in pages:
        private |= shingles(page.text)
        # A one- or two-word title is an ordinary word, found anywhere.
        if len(_WORD.findall(page.title)) >= TITLE_WORDS:
            names.add(" ".join(fold(page.title).split()))
        names.add(fold(page.source_url))
    names |= {fold(path.stem) for path in EXPORT.glob("*.md") if len(path.stem) >= 12}
    leaking: list[str] = []
    for name in filter(None, listed):
        path = ROOT / name.decode()
        if not path.is_file() or path.is_symlink():
            continue
        text = path.read_bytes().decode("utf-8", errors="ignore")
        found = shingles(text, keep_markup=True)
        if "<" in text:  # markup can split a quote; read it both ways
            found |= shingles(text)
        folded = " ".join(fold(visible_text(text)).split())
        if private & found or any(title in folded for title in names):
            leaking.append(name.decode())
    assert leaking == []


class _Tables(HTMLParser):
    """Each HTML table's data cells, as text without spaces, in source order.

    Written apart from the parser under test, so the check does not trust it.
    """

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[str]] = []
        self._open: list[list[list[tuple[bool, str]]]] = []
        self._cell: tuple[bool, list[str]] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self._open.append([])
        elif tag == "tr" and self._open:
            self._open[-1].append([])
        elif tag in ("td", "th") and self._open and self._open[-1]:
            self._cell = (tag == "th", [])

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell[1].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None and self._open:
            header, parts = self._cell
            self._open[-1][-1].append((header, "".join("".join(parts).split())))
            self._cell = None
        elif tag == "table" and self._open:
            rows = self._open.pop()
            self.tables.append(
                [
                    text
                    for row in rows
                    if not (row and all(header for header, _ in row))
                    for header, text in row
                    if text and not header
                ]
            )


def test_every_table_value_of_the_largest_page_follows_its_column_label(
    documents: tuple[CorpusDocument, ...],
) -> None:
    largest = max(documents, key=lambda document: len(document.content))
    oracle = _Tables()
    oracle.feed(largest.page.text)
    blocks = [
        block
        for block in parse_markdown(largest.page.text).blocks
        if block.kind is BlockKind.TABLE
    ]
    assert len(oracle.tables) == len(blocks) > 0
    unlabelled = 0
    for values, block in zip(oracle.tables, blocks, strict=True):
        lines = ["".join(line.split()) for line in block.text.split("\n")]
        for value in values:
            if not any(f":{value}" in line or f"/{value}" in line for line in lines):
                unlabelled += 1
    assert unlabelled == 0, f"page {largest.page.page_id}: {unlabelled} values"


def _scripts(word: str) -> set[str]:
    return {
        "latin" if "a" <= character.lower() <= "z" else "cyrillic"
        for character in word
        if ("a" <= character.lower() <= "z")
        or (_CYRILLIC_FIRST <= character <= _CYRILLIC_LAST)
    }


def test_mixed_script_identifiers_reach_the_chunks_unchanged(
    documents: tuple[CorpusDocument, ...],
) -> None:
    checked = 0
    for document in documents:
        visible = visible_text(document.page.text)
        mixed = {word for word in _WORD.findall(visible) if len(_scripts(word)) == 2}
        if not mixed:
            continue
        chunked = "\n".join(
            chunk.text
            for chunk in chunk_by_structure(parse_markdown(document.page.text))
        )
        lost = sorted(word for word in mixed if word not in chunked)
        assert not lost, f"page {document.page.page_id}: {len(lost)} identifiers lost"
        checked += len(mixed)
    assert checked > 0
