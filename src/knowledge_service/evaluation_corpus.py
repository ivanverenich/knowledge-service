"""The private Confluence evaluation corpus: select it, pin it, and offer it.

The learner's Confluence export lives in the Git-ignored
`datasets/private/confluence/`: one Markdown file per page, its front matter
first. This module turns the pages into Documents the ingestion pipeline can
read, and pins exactly which text that is with a committed manifest.

What a caller can rely on:

- **Front matter never reaches a Document.** Every front matter line is
  `key: <JSON value>`. It is read into fields and cut off, because the
  Markdown parser would turn it into a heading above every Chunk.
- **Text kept exactly.** Normalization drops the front matter, writes every
  line ending as a newline, and trims blank lines at both ends. Nothing else:
  no Unicode normalization, so a Cyrillic letter inside a Latin identifier
  stays Cyrillic.
- **Selected on purpose.** A page with no visible text, only HTML comments
  or tags, is an empty section container and is excluded. A page of at most `STUB_WORDS`
  words is kept and flagged as a stub. A page whose title starts with
  "Видалити" ("delete") is kept and flagged stale: a deliberately outdated
  Document, never live truth.
- **One Access Grant per Document.** A kept page is readable by exactly one
  group: the group of the nearest page, itself or an ancestor, that the
  access file names. A page under no named section raises `UnmappedSection`.
- **Pinned.** `manifest_text` gives the same bytes for the same export and
  add-on. The manifest holds page IDs, versions, sizes, hashes, groups, and
  flags, all in ASCII; never a title, a URL, or page text. `check_export`
  refuses an export that differs from the committed manifest, naming the
  first Document that differs.
- **Quiet.** Errors and reprs name page IDs, corpus paths, and field names;
  never a title, a URL, a file name, or page text.
"""

import hashlib
import json
import re
import sys
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from knowledge_service.ingestion.grant_normalization import PrincipalDirectory
from knowledge_service.ingestion.sources import (
    InvalidSource,
    SourceAccess,
    SourceMetadata,
    SourcePage,
    SourceRecord,
)

# Raise when what `read_export` makes of a page's bytes changes.
CORPUS_NORMALIZATION_VERSION = "confluence-import/1"
MANIFEST_VERSION = 1
CORPUS_NAME = "confluence-banking-uk"
STUB_WORDS = 50
MAX_PAGE_BYTES = 5_000_000
REPORT_FILE = "REPORT.md"
STALE_PREFIX = "видалити"
# Eight words in a row shared with a page is a quote, not a coincidence.
SHINGLE_WORDS = 8

_FIELDS = frozenset(
    {
        "title",
        "source_url",
        "page_id",
        "page_version",
        "exported_at",
        "language",
        "parent_page_id",
        "breadcrumbs",
    }
)
_OPENING = "---\n"
_CLOSING = "\n---\n"
_DIGITS = re.compile(r"[0-9]+")
# A group name: lowercase words joined by hyphens, such as `bank-statements`.
_GROUP = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# Letters and digits; `_` counts as a word character in `\w`, not here.
_WORD = re.compile(r"[^\W_]+")


class InvalidExport(ValueError):
    """The export, the access file, or the manifest breaks a rule."""


class UnmappedSection(InvalidExport):
    """A kept page sits under no section the access file names."""

    def __init__(self, page_id: str) -> None:
        super().__init__(f"page {page_id} is under no section of the access file")
        self.page_id = page_id


class CorpusMismatch(InvalidExport):
    """The export differs from the committed manifest at one Document."""

    def __init__(self, document: str, detail: str) -> None:
        super().__init__(f"{document}: {detail}")
        self.document = document


class ChangedDocument(CorpusMismatch):
    """A Document's bytes, version, title, group, or flags changed."""


class MissingDocument(CorpusMismatch):
    """The manifest lists a Document the export no longer has."""


class UnexpectedDocument(CorpusMismatch):
    """The export has a Document the manifest does not list."""


@dataclass(frozen=True, slots=True)
class ExportedPage:
    """One exported page: its front matter fields and its normalized text."""

    page_id: str
    page_version: int
    parent_page_id: str | None
    exported_at: datetime
    title: str = field(repr=False)
    source_url: str = field(repr=False)
    text: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class CorpusAccess:
    """Who reads each section: section page ID -> group name, such as `payments`.

    A group name `payments` is the group path `/payments` of `issuer`.
    """

    issuer: str
    sections: Mapping[str, str]

    def __post_init__(self) -> None:
        for page_id, group in self.sections.items():
            if not _DIGITS.fullmatch(page_id):
                raise InvalidExport("a section must be a page ID of digits")
            if not _GROUP.fullmatch(group):
                raise InvalidExport(f"section {page_id} names an invalid group")

    def principal_directory(self) -> PrincipalDirectory:
        """The directory that maps each `group:<name>` to its path `/<name>`."""
        groups = {group: f"/{group}" for group in sorted(set(self.sections.values()))}
        return PrincipalDirectory(issuer=self.issuer, groups=groups)


@dataclass(frozen=True, slots=True)
class CorpusDocument:
    """A kept page with its one reader group and its flags."""

    page: ExportedPage
    group: str
    stub: bool
    stale: bool

    @property
    def document(self) -> str:
        """The corpus path an Evaluation Case names this Document by."""
        return f"confluence/{self.page.page_id}"

    @property
    def content(self) -> bytes:
        return self.page.text.encode()


def read_export(directory: Path) -> tuple[ExportedPage, ...]:
    """Read every page file of the export, sorted by page ID.

    The report file is skipped; a symbolic link or a file over
    `MAX_PAGE_BYTES` raises, as does a page ID used twice.
    """
    pages: dict[str, ExportedPage] = {}
    files = sorted(path for path in directory.glob("*.md") if path.name != REPORT_FILE)
    for number, path in enumerate(files, start=1):
        page = _page(_read(path, f"page file {number}"), number)
        if page.page_id in pages:
            raise InvalidExport(f"page {page.page_id} is exported twice")
        pages[page.page_id] = page
    return tuple(pages[page_id] for page_id in sorted(pages))


def _read(path: Path, name: str) -> bytes:
    """A regular file's bytes; any failure names `name`, never the path.

    The file name of an export page is its title, so `OSError`, which
    repeats the path, is replaced rather than chained.
    """
    try:
        if path.is_symlink() or not path.is_file():
            raise InvalidExport(f"{name} is not a regular file")
        if path.stat().st_size > MAX_PAGE_BYTES:
            raise InvalidExport(f"{name} is over {MAX_PAGE_BYTES} bytes")
        return path.read_bytes()
    except OSError:
        raise InvalidExport(f"{name} cannot be read") from None


def _page(raw: bytes, number: int) -> ExportedPage:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InvalidExport(f"page file {number} is not UTF-8") from None
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    end = text.find(_CLOSING, len(_OPENING) - 1)
    if not text.startswith(_OPENING) or end < 0:
        raise InvalidExport(f"page file {number} has no front matter")
    fields = _front_matter(text[len(_OPENING) : end].split("\n"), number)
    page_id = fields["page_id"]
    if not isinstance(page_id, str) or not _DIGITS.fullmatch(page_id):
        raise InvalidExport(f"page file {number}: page_id must be digits")
    body = text[end + len(_CLOSING) :].strip("\n")
    return ExportedPage(
        page_id=page_id,
        page_version=_version(fields["page_version"], page_id),
        parent_page_id=_parent(fields["parent_page_id"], page_id),
        exported_at=_timestamp(fields["exported_at"], page_id),
        title=_text_field(fields["title"], "title", page_id),
        source_url=_text_field(fields["source_url"], "source_url", page_id),
        text=f"{body}\n" if body else "",
    )


def _front_matter(lines: list[str], number: int) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for line in lines:
        key, separator, value = line.partition(": ")
        if not separator or key not in _FIELDS or key in fields:
            raise InvalidExport(f"page file {number} has a malformed front matter line")
        try:
            fields[key] = json.loads(value)
        except ValueError:
            raise InvalidExport(
                f"page file {number}: {key} is not a JSON value"
            ) from None
    if missing := sorted(_FIELDS - fields.keys()):
        raise InvalidExport(f"page file {number} lacks {', '.join(missing)}")
    return fields


def _text_field(value: object, name: str, page_id: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidExport(f"page {page_id}: {name} must be non-empty text")
    try:
        value.encode()
    except UnicodeEncodeError:
        # JSON can spell a lone surrogate, which no UTF-8 text can hold.
        raise InvalidExport(f"page {page_id}: {name} is not valid text") from None
    return value


def _version(value: object, page_id: str) -> int:
    if not isinstance(value, str) or not _DIGITS.fullmatch(value) or len(value) > 9:
        raise InvalidExport(f"page {page_id}: page_version must be digits")
    return int(value)


def _parent(value: object, page_id: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _DIGITS.fullmatch(value):
        raise InvalidExport(f"page {page_id}: parent_page_id must be digits or null")
    return value


def _timestamp(value: object, page_id: str) -> datetime:
    try:
        moment = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        moment = None
    if moment is None or moment.utcoffset() != timedelta(0):
        raise InvalidExport(f"page {page_id}: exported_at must be a UTC timestamp")
    return moment


def visible_text(text: str) -> str:
    """The text with every HTML comment and tag replaced by one space.

    One pass from left to right. A comment or tag that never closes runs to
    the end of the text, so a page full of openers still costs linear time.
    """
    parts: list[str] = []
    position = 0
    while (start := text.find("<", position)) >= 0:
        parts.append(text[position:start])
        closing = "-->" if text.startswith("<!--", start) else ">"
        end = text.find(closing, start + 1)
        if end < 0:
            position = len(text)
            break
        parts.append(" ")
        position = end + len(closing)
    parts.append(text[position:])
    return "".join(parts)


def fold(text: str) -> str:
    """The text as a reader sees it, whatever way it was typed.

    NFKC joins a letter and its separate accent into one character, format
    characters such as a soft hyphen or a zero-width space are dropped, and
    case is ignored. Used only to find copies, never on stored text.
    """
    if text.isascii():
        return text.casefold()  # nothing for NFKC or the filter to change
    composed = unicodedata.normalize("NFKC", text)
    return composed.translate(_format_characters()).casefold()


@cache
def _format_characters() -> dict[int, None]:
    """A `str.translate` table that deletes every format (Cf) character."""
    return {
        code: None
        for code in range(sys.maxunicode + 1)
        if unicodedata.category(chr(code)) == "Cf"
    }


def shingles(text: str, *, keep_markup: bool = False) -> frozenset[tuple[str, ...]]:
    """Every run of `SHINGLE_WORDS` folded words of the text.

    Comments and tags are removed first, unless `keep_markup`: a page's
    words are its visible ones, but in a committed file a `<` may be a
    comparison, so a scan checks that file both ways.
    """
    words = _WORD.findall(fold(text if keep_markup else visible_text(text)))
    return frozenset(
        tuple(words[index : index + SHINGLE_WORDS])
        for index in range(len(words) - SHINGLE_WORDS + 1)
    )


def is_container(page: ExportedPage) -> bool:
    """True for a page with no visible text: an empty section."""
    return not visible_text(page.text).strip()


def word_count(page: ExportedPage) -> int:
    """The words of the page's visible text."""
    return len(_WORD.findall(visible_text(page.text)))


def is_stale(page: ExportedPage) -> bool:
    """True for a page whose title starts with "Видалити", in any case."""
    return page.title.strip().casefold().startswith(STALE_PREFIX)


def load_access(path: Path) -> CorpusAccess:
    """Read the access file: `{"issuer": ..., "sections": {page ID: group}}`."""
    try:
        data: object = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        raise InvalidExport("the access file cannot be read as JSON") from None
    if not isinstance(data, dict):
        raise InvalidExport("the access file must be an object")
    fields: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
    issuer, sections = fields.get("issuer"), fields.get("sections")
    if not isinstance(issuer, str) or not isinstance(sections, dict):
        raise InvalidExport("the access file needs an issuer and sections")
    named: dict[str, Any] = sections  # pyright: ignore[reportUnknownVariableType]
    if not all(isinstance(group, str) for group in named.values()):
        raise InvalidExport("every section must name a group")
    return CorpusAccess(issuer=issuer, sections=dict(named))


def select_documents(
    pages: Sequence[ExportedPage], access: CorpusAccess
) -> tuple[tuple[CorpusDocument, ...], tuple[str, ...]]:
    """Return the kept Documents and the page IDs of the excluded containers."""
    by_id = {page.page_id: page for page in pages}
    kept: list[CorpusDocument] = []
    excluded: list[str] = []
    for page in pages:
        if is_container(page):
            excluded.append(page.page_id)
            continue
        kept.append(
            CorpusDocument(
                page=page,
                group=_group(page.page_id, by_id, access),
                stub=word_count(page) <= STUB_WORDS,
                stale=is_stale(page),
            )
        )
    return tuple(kept), tuple(excluded)


def _group(
    page_id: str, pages: Mapping[str, ExportedPage], access: CorpusAccess
) -> str:
    current: str | None = page_id
    # One step per page at most, so a parent cycle cannot loop forever.
    for _ in range(len(pages) + 1):
        if current is None:
            break
        if (group := access.sections.get(current)) is not None:
            return group
        parent = pages.get(current)
        current = None if parent is None else parent.parent_page_id
    raise UnmappedSection(page_id)


def build_manifest(
    pages: Sequence[ExportedPage], access: CorpusAccess, addon: Path
) -> dict[str, Any]:
    """The manifest of the export and the add-on, as plain JSON values."""
    if not pages:
        raise InvalidExport("the export has no pages")
    documents, excluded = select_documents(pages, access)
    groups = set(access.sections.values())
    addon_pages = addon_files(addon)
    for path, _ in addon_pages:
        if (folder := path.split("/")[0]) != "public" and folder not in groups:
            raise InvalidExport(
                f"add-on folder {folder} is no group of the access file"
            )
    return {
        "manifest_version": MANIFEST_VERSION,
        "corpus": CORPUS_NAME,
        "normalization_version": CORPUS_NORMALIZATION_VERSION,
        "exported_at": max(page.exported_at for page in pages).isoformat(),
        "documents": [
            {
                "document": document.document,
                "page_id": document.page.page_id,
                "page_version": document.page.page_version,
                "title_sha256": _sha256(document.page.title.encode()),
                "source_url_sha256": _sha256(document.page.source_url.encode()),
                "exported_at": document.page.exported_at.isoformat(),
                "size_bytes": len(document.content),
                "text_sha256": _sha256(document.content),
                "group": document.group,
                "stale": document.stale,
                "stub": document.stub,
            }
            for document in documents
        ],
        "excluded": [
            {"page_id": page_id, "reason": "empty_container"} for page_id in excluded
        ],
        "addon": [
            {
                "document": f"addon/{path}",
                "size_bytes": len(content),
                "sha256": _sha256(content),
                "group": None if path.split("/")[0] == "public" else path.split("/")[0],
            }
            for path, content in addon_pages
        ],
    }


def addon_files(addon: Path) -> list[tuple[str, bytes]]:
    """Every page of the add-on as (path under it, bytes), sorted.

    A page is a `.md` file directly inside a folder named after its group,
    or inside `public/`. Ingestion reads every file under a folder, so any
    other file there, such as `notes.txt` or `sub/page.md`, is refused
    instead of being ingested without a pin. Files at the top, such as the
    README, are not pages.
    """
    try:
        found = sorted(
            path
            for folder in addon.iterdir()
            if folder.is_dir() and not folder.is_symlink()
            for path in folder.rglob("*")
            if not path.is_dir() or path.is_symlink()
        )
    except OSError:
        raise InvalidExport("the add-on cannot be listed") from None
    files: list[tuple[str, bytes]] = []
    for path in found:
        name = path.relative_to(addon).as_posix()
        if len(path.relative_to(addon).parts) != 2 or path.suffix != ".md":
            raise InvalidExport(f"add-on file {name} is not a page")
        files.append((name, _read(path, f"add-on file {name}")))
    return files


def manifest_text(manifest: Mapping[str, Any]) -> str:
    """The manifest's one canonical spelling: sorted keys, ASCII, one newline."""
    return json.dumps(manifest, ensure_ascii=True, indent=2, sort_keys=True) + "\n"


def check_export(expected: Mapping[str, Any], committed: Path) -> None:
    """Raise unless the committed manifest is exactly `expected`.

    A differing Document raises a `CorpusMismatch` naming it; the first one
    in corpus-path order is reported.
    """
    try:
        recorded_text = committed.read_text(encoding="utf-8")
        recorded: object = json.loads(recorded_text)
    except OSError, ValueError:
        raise InvalidExport("the committed manifest cannot be read as JSON") from None
    if not isinstance(recorded, dict):
        raise InvalidExport("the committed manifest must be an object")
    manifest: dict[str, Any] = recorded  # pyright: ignore[reportUnknownVariableType]
    for key in ("manifest_version", "corpus", "normalization_version"):
        if manifest.get(key) != expected[key]:
            raise InvalidExport(f"the manifest's {key} differs from this import")
    _compare(
        _entries(expected, "documents", "document")
        | _entries(expected, "addon", "document"),
        _entries(manifest, "documents", "document")
        | _entries(manifest, "addon", "document"),
    )
    _compare(
        _entries(expected, "excluded", "page_id"),
        _entries(manifest, "excluded", "page_id"),
    )
    if recorded_text != manifest_text(expected):
        raise InvalidExport("the manifest differs from this import outside its entries")


def _entries(manifest: Mapping[str, Any], key: str, name: str) -> dict[str, Any]:
    items = manifest.get(key)
    if not isinstance(items, list):
        raise InvalidExport(f"the manifest's {key} must be a list")
    entries: dict[str, Any] = {}
    for item in items:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(item, dict) or not isinstance(item.get(name), str):  # pyright: ignore[reportUnknownMemberType]
            raise InvalidExport(f"every entry of the manifest's {key} needs {name}")
        entries[item[name]] = item
    return entries


def _compare(expected: Mapping[str, Any], recorded: Mapping[str, Any]) -> None:
    for document in sorted(expected.keys() | recorded.keys()):
        if document not in recorded:
            raise UnexpectedDocument(document, "not in the committed manifest")
        if document not in expected:
            raise MissingDocument(document, "listed by the manifest, not exported")
        differing = sorted(
            key
            for key in expected[document].keys() | recorded[document].keys()
            if expected[document].get(key) != recorded[document].get(key)
        )
        if differing:
            raise ChangedDocument(document, f"{', '.join(differing)} changed")


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class ExportSource:
    """SourcePort over the selected Documents, each with its own group.

    A record's external ID is its page ID, its version the SHA-256 of its
    text, and its access the one group of its section.
    """

    def __init__(self, documents: Sequence[CorpusDocument]) -> None:
        self._documents = sorted(documents, key=lambda document: document.page.page_id)

    async def fetch_page(self, *, checkpoint: str | None, page_size: int) -> SourcePage:
        if page_size < 1:
            raise InvalidSource("page size must be at least 1")
        remaining = [
            document
            for document in self._documents
            if checkpoint is None or document.page.page_id > checkpoint
        ]
        selected = remaining[:page_size]
        return SourcePage(
            records=tuple(_record(document) for document in selected),
            next_checkpoint=(
                selected[-1].page.page_id if len(remaining) > page_size else None
            ),
        )


def _record(document: CorpusDocument) -> SourceRecord:
    page, content = document.page, document.content
    return SourceRecord.present(
        external_id=page.page_id,
        version=_sha256(content),
        media_type="text/markdown",
        content=content,
        access=SourceAccess(public=False, principals=(f"group:{document.group}",)),
        metadata=SourceMetadata(
            title=page.title,
            modified_at=page.exported_at,
            size_bytes=len(content),
            web_url=page.source_url,
        ),
    )
