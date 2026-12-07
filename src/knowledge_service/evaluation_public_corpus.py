"""The public evaluation corpus: Kubernetes documentation in English and Ukrainian.

The Kubernetes website repository holds every documentation page in English
under `content/en/docs/` and many of them translated under `content/uk/docs/`,
all under one license (CC BY 4.0). This module pins a chosen set of those
pages at one Git commit and rebuilds exactly that set on any machine.

Two committed files describe the corpus, in `datasets/public-corpus/`:

- `selection.json`, written by a person: the repository, the commit, the
  license terms, and the pages chosen. Each page is taken in both languages.
- `manifest.json`, written by `build_manifest`: the same choice plus the
  size and SHA-256 of every file, the license file included. It is the
  license inventory: every Document names its license, and every license
  names its file and that file's hash.

The page text itself is never committed. `fetch_snapshot` downloads it into a
Git-ignored folder and keeps a file only when its bytes match the manifest.

What a caller can rely on:

- **Only approved material.** A license outside `APPROVED_LICENSES` is
  refused, and only Markdown pages under `content/en/docs/` and
  `content/uk/docs/` can be named. Images, logos, site code, and examples
  can never be fetched.
- **Exact bytes.** A file is written only after its size and SHA-256 equal
  the manifest's. A file that differs raises `ChangedFile` and writes nothing.
- **Bounded calls.** One host, one commit, no redirects, no compressed
  bodies, a timeout per read and a deadline per download, and never more
  bytes read than the manifest allows (`MAX_FILE_BYTES` while building it).
- **Safe to repeat.** A file that already matches is not downloaded again,
  and a file appears under its name only once complete. An interrupted fetch
  leaves verified files and at most one partial file, which the next fetch
  removes. Nothing here retries: running the fetch again is the retry.
- **Quiet.** Errors name Document IDs and field names, never page text.
"""

import asyncio
import contextlib
import hashlib
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

MANIFEST_VERSION = 1
APPROVED_LICENSES = frozenset({"CC-BY-4.0"})
LANGUAGES = ("en", "uk")
DOCUMENT_PREFIX = "kubernetes"
MAX_DOCUMENTS = 200
MAX_FILE_BYTES = 1_000_000
REQUEST_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
# The most one download may take in all, however slowly bytes trickle in.
REQUEST_DEADLINE_SECONDS = 120.0
MAX_ATTRIBUTION_CHARACTERS = 300
ATTRIBUTION_FILE = "ATTRIBUTION.md"
PARTIAL_FILE = ".partial"

_REPOSITORY = re.compile(r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_-]+)")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
# A page path under `docs/`: lowercase segments, no dots before `.md`.
_PAGE = re.compile(r"(?:[a-z0-9_][a-z0-9_-]*/)*[a-z0-9_][a-z0-9_-]*\.md")
# A top-level file name, such as `LICENSE`.
_LICENSE_FILE = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9]+)?")
_CORPUS = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# Names in the snapshot folder that the license file must not take.
_RESERVED = (ATTRIBUTION_FILE, PARTIAL_FILE, *LANGUAGES)


class InvalidPublicCorpus(ValueError):
    """The selection, the manifest, or the snapshot folder breaks a rule."""


class UnapprovedLicense(InvalidPublicCorpus):
    """The selection or the manifest names a license nobody approved."""


class SnapshotMismatch(InvalidPublicCorpus):
    """The snapshot differs from the manifest at one file."""

    def __init__(self, document: str, detail: str) -> None:
        super().__init__(f"{document}: {detail}")
        self.document = document


class ChangedFile(SnapshotMismatch):
    """A file's bytes differ from its pinned size or SHA-256."""


class MissingFile(SnapshotMismatch):
    """The manifest lists a file the snapshot folder does not have."""


class UnexpectedFile(SnapshotMismatch):
    """The snapshot folder has a file the manifest does not list."""


class FetchFailed(Exception):
    """A download did not return the file: a status, a timeout, a refusal."""

    def __init__(self, document: str, detail: str) -> None:
        super().__init__(f"{document}: {detail}")
        self.document = document


@dataclass(frozen=True, slots=True)
class LicenseTerms:
    """One license: its SPDX ID, its file in the repository, how to credit."""

    license_id: str
    file: str
    attribution: str


@dataclass(frozen=True, slots=True)
class Selection:
    """What a person chose: a repository, a commit, a license, and pages."""

    corpus: str
    repository: str
    commit: str
    license: LicenseTerms
    pages: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PinnedFile:
    """One file of the snapshot with its pinned size and hash.

    `document` is what an Evaluation Case names it by, `source_path` its
    path in the repository, and `local_path` its path in the snapshot folder.
    """

    document: str
    source_path: str
    local_path: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class Manifest:
    """The pinned snapshot: where it comes from and every file in it."""

    corpus: str
    repository: str
    commit: str
    license: LicenseTerms
    license_file: PinnedFile
    documents: tuple[PinnedFile, ...]

    @property
    def files(self) -> tuple[PinnedFile, ...]:
        return (self.license_file, *self.documents)

    def url(self, pinned: PinnedFile) -> str:
        """The raw download address of one file at the pinned commit."""
        return raw_url(self.repository, self.commit, pinned.source_path)


@dataclass(frozen=True, slots=True)
class FetchReport:
    """How many files one fetch downloaded and how many it kept as they were."""

    downloaded: int
    reused: int


def raw_url(repository: str, commit: str, source_path: str) -> str:
    match = _REPOSITORY.fullmatch(repository)
    if match is None:
        raise InvalidPublicCorpus(
            "repository must be https://github.com/<owner>/<name>"
        )
    owner, name = match.groups()
    return f"https://raw.githubusercontent.com/{owner}/{name}/{commit}/{source_path}"


def page_file(language: str, page: str) -> tuple[str, str, str]:
    """A page's Document ID, repository path, and snapshot path."""
    return (
        f"{DOCUMENT_PREFIX}/{language}/{page}",
        f"content/{language}/docs/{page}",
        f"{language}/{page}",
    )


def load_selection(path: Path) -> Selection:
    """Read and check the selection a person wrote."""
    fields = _object(_read_json(path, "the selection"), "the selection")
    pages = fields.get("pages")
    if not isinstance(pages, list) or not pages:
        raise InvalidPublicCorpus("the selection needs a non-empty list of pages")
    chosen: list[str] = []
    for page in pages:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(page, str) or not _PAGE.fullmatch(page):
            raise InvalidPublicCorpus(
                "every page must be a lowercase path ending in .md"
            )
        chosen.append(page)
    if len(set(chosen)) != len(chosen):
        raise InvalidPublicCorpus("a page is selected twice")
    if len(chosen) * len(LANGUAGES) > MAX_DOCUMENTS:
        raise InvalidPublicCorpus(f"the selection is over {MAX_DOCUMENTS} Documents")
    return Selection(
        corpus=_corpus(fields.get("corpus")),
        repository=_repository(fields.get("repository")),
        commit=_commit(fields.get("commit")),
        license=_license(fields.get("license")),
        pages=tuple(sorted(chosen)),
    )


async def build_manifest(
    selection: Selection, client: httpx.AsyncClient
) -> dict[str, Any]:
    """Download every selected file once and record its size and hash.

    Run on purpose, when a person changes the selection; the result is
    reviewed and committed like code.
    """
    license_path = selection.license.file
    license_bytes = await _download(
        client,
        raw_url(selection.repository, selection.commit, license_path),
        limit=MAX_FILE_BYTES,
        document=license_path,
        pinned=False,
    )
    documents: list[dict[str, Any]] = []
    for page in selection.pages:
        for language in LANGUAGES:
            document, source_path, _ = page_file(language, page)
            content = await _download(
                client,
                raw_url(selection.repository, selection.commit, source_path),
                limit=MAX_FILE_BYTES,
                document=document,
                pinned=False,
            )
            documents.append(
                {
                    "document": document,
                    "language": language,
                    "page": page,
                    "license": selection.license.license_id,
                    "sha256": _sha256(content),
                    "size_bytes": len(content),
                }
            )
    return {
        "manifest_version": MANIFEST_VERSION,
        "corpus": selection.corpus,
        "repository": selection.repository,
        "commit": selection.commit,
        "licenses": [
            {
                "license": selection.license.license_id,
                "file": license_path,
                "attribution": selection.license.attribution,
                "sha256": _sha256(license_bytes),
                "size_bytes": len(license_bytes),
            }
        ],
        "documents": sorted(documents, key=lambda entry: entry["document"]),
    }


def manifest_text(manifest: Mapping[str, Any]) -> str:
    """The manifest's one canonical spelling: sorted keys, ASCII, one newline."""
    return json.dumps(manifest, ensure_ascii=True, indent=2, sort_keys=True) + "\n"


def load_manifest(path: Path) -> Manifest:
    """Read and check the committed manifest.

    Every value that becomes a URL or a file path is checked here, before
    any download or write: the manifest decides where bytes go.
    """
    fields = _object(_read_json(path, "the manifest"), "the manifest")
    version = fields.get("manifest_version")
    if type(version) is not int or version != MANIFEST_VERSION:
        raise InvalidPublicCorpus("the manifest's version is not supported")
    licenses = fields.get("licenses")
    if not isinstance(licenses, list) or len(licenses) != 1:  # pyright: ignore[reportUnknownArgumentType]
        raise InvalidPublicCorpus("the manifest must list exactly one license")
    entry = _object(licenses[0], "the license entry")  # pyright: ignore[reportUnknownArgumentType]
    terms = _license(
        {key: entry.get(key) for key in ("license", "file", "attribution")}
    )
    license_file = PinnedFile(
        document=terms.file,
        source_path=terms.file,
        local_path=terms.file,
        sha256=_hash(entry.get("sha256"), terms.file),
        size_bytes=_size(entry.get("size_bytes"), terms.file),
    )
    items = fields.get("documents")
    if not isinstance(items, list) or not items:
        raise InvalidPublicCorpus("the manifest needs a non-empty list of documents")
    if len(items) > MAX_DOCUMENTS:  # pyright: ignore[reportUnknownArgumentType]
        raise InvalidPublicCorpus(f"the manifest is over {MAX_DOCUMENTS} Documents")
    documents: list[PinnedFile] = []
    for item in items:  # pyright: ignore[reportUnknownVariableType]
        documents.append(_pinned_document(_object(item, "a document entry"), terms))  # pyright: ignore[reportUnknownArgumentType]
    names = [pinned.document for pinned in documents]
    if len(set(names)) != len(names):
        raise InvalidPublicCorpus("a Document is listed twice")
    return Manifest(
        corpus=_corpus(fields.get("corpus")),
        repository=_repository(fields.get("repository")),
        commit=_commit(fields.get("commit")),
        license=terms,
        license_file=license_file,
        documents=tuple(sorted(documents, key=lambda pinned: pinned.document)),
    )


def _pinned_document(entry: Mapping[str, Any], terms: LicenseTerms) -> PinnedFile:
    document = entry.get("document")
    name = (
        document if isinstance(document, str) and document.isascii() else "a document"
    )
    language, page = entry.get("language"), entry.get("page")
    if language not in LANGUAGES:
        raise InvalidPublicCorpus(
            f"{name}: language must be one of {', '.join(LANGUAGES)}"
        )
    if not isinstance(page, str) or not _PAGE.fullmatch(page):
        raise InvalidPublicCorpus(
            f"{name}: page must be a lowercase path ending in .md"
        )
    expected, source_path, local_path = page_file(str(language), page)
    if document != expected:
        raise InvalidPublicCorpus(f"{name}: document must be {expected}")
    if entry.get("license") != terms.license_id:
        raise InvalidPublicCorpus(f"{expected}: names no license of the inventory")
    return PinnedFile(
        document=expected,
        source_path=source_path,
        local_path=local_path,
        sha256=_hash(entry.get("sha256"), expected),
        size_bytes=_size(entry.get("size_bytes"), expected),
    )


async def fetch_snapshot(
    manifest: Manifest, target: Path, client: httpx.AsyncClient
) -> FetchReport:
    """Make `target` hold exactly the pinned files, downloading what is missing.

    Refuses a folder that holds a file the manifest does not list before any
    download. A file already matching is kept; any other is downloaded and
    replaced only when the download matches. Ends with `check_snapshot`.
    """
    _prepare(manifest, target)
    downloaded = reused = 0
    for pinned in manifest.files:
        local = target / pinned.local_path
        if _matches(local, pinned):
            reused += 1
            continue
        content = await _download(
            client,
            manifest.url(pinned),
            limit=pinned.size_bytes,
            document=pinned.document,
            pinned=True,
        )
        if len(content) != pinned.size_bytes or _sha256(content) != pinned.sha256:
            raise ChangedFile(pinned.document, "the download differs from the manifest")
        _write(target, pinned.local_path, content)
        downloaded += 1
    _write(target, ATTRIBUTION_FILE, attribution_text(manifest).encode())
    check_snapshot(manifest, target)
    return FetchReport(downloaded=downloaded, reused=reused)


def _prepare(manifest: Manifest, target: Path) -> None:
    """Create the folder, drop a partial file, and refuse unlisted files."""
    if target.is_symlink():
        raise InvalidPublicCorpus("the snapshot folder must not be a symbolic link")
    partial = target / PARTIAL_FILE
    try:
        target.mkdir(parents=True, exist_ok=True)
        if partial.is_dir() and not partial.is_symlink():
            raise InvalidPublicCorpus(f"{PARTIAL_FILE} is a folder")
        partial.unlink(missing_ok=True)
    except OSError:
        raise InvalidPublicCorpus("the snapshot folder cannot be prepared") from None
    _refuse_unexpected(manifest, target)


def check_snapshot(manifest: Manifest, target: Path) -> None:
    """Raise unless `target` holds exactly the pinned files and the attribution."""
    if target.is_symlink() or not target.is_dir():
        raise InvalidPublicCorpus("the snapshot folder does not exist")
    _refuse_unexpected(manifest, target)
    for pinned in manifest.files:
        local = target / pinned.local_path
        if not local.exists() and not local.is_symlink():
            raise MissingFile(pinned.document, "not in the snapshot folder")
        if not _matches(local, pinned):
            raise ChangedFile(pinned.document, "differs from the manifest")
    attribution = target / ATTRIBUTION_FILE
    if not attribution.exists() and not attribution.is_symlink():
        raise MissingFile(ATTRIBUTION_FILE, "not in the snapshot folder")
    if _bytes(attribution) != attribution_text(manifest).encode():
        raise ChangedFile(ATTRIBUTION_FILE, "differs from the manifest")


def attribution_text(manifest: Manifest) -> str:
    """The credit the license asks for, with the exact source of every file."""
    lines = [
        f"# {manifest.corpus}",
        "",
        manifest.license.attribution,
        "",
        f"- License: {manifest.license.license_id},"
        f" full text in `{manifest.license.file}`",
        f"- Source: {manifest.repository} at commit {manifest.commit}",
        "- Changes: none; every file is the exact bytes of that commit",
        "",
        "## Files",
        "",
    ]
    lines += [
        f"- `{pinned.local_path}` from `{pinned.source_path}`"
        for pinned in manifest.documents
    ]
    return "\n".join(lines) + "\n"


def _refuse_unexpected(manifest: Manifest, target: Path) -> None:
    allowed = {pinned.local_path for pinned in manifest.files} | {ATTRIBUTION_FILE}
    for name in sorted(_listed(target)):
        if name not in allowed:
            shown = name if name.isascii() else "a file with a non-ASCII name"
            raise UnexpectedFile(shown, "is not listed by the manifest")


def _listed(target: Path) -> Iterator[str]:
    """Every entry under `target` that is not a real folder, as a relative path.

    A folder that cannot be read raises instead of being skipped, so a file
    hidden inside it cannot pass the check.
    """

    def refuse(error: OSError) -> None:
        raise InvalidPublicCorpus("a folder of the snapshot cannot be listed") from None

    for folder, subfolders, files in target.walk(on_error=refuse):
        for name in subfolders:
            if (folder / name).is_symlink():
                yield (folder / name).relative_to(target).as_posix()
        for name in files:
            yield (folder / name).relative_to(target).as_posix()


def _matches(local: Path, pinned: PinnedFile) -> bool:
    """True when `local` is a regular file with exactly the pinned bytes."""
    content = _bytes(local)
    return (
        content is not None
        and len(content) == pinned.size_bytes
        and _sha256(content) == pinned.sha256
    )


def _bytes(local: Path) -> bytes | None:
    """A regular file's bytes, or None for a link, a folder, or an unreadable file."""
    try:
        if local.is_symlink() or not local.is_file():
            return None
        if local.stat().st_size > MAX_FILE_BYTES:
            return None
        return local.read_bytes()
    except OSError:
        return None


async def _download(
    client: httpx.AsyncClient, url: str, *, limit: int, document: str, pinned: bool
) -> bytes:
    """The body of one GET, refused past `limit` bytes.

    No redirect is followed and no compressed body accepted, so the bytes
    read are the bytes sent, and a small reply cannot expand into a large one.
    """
    body = bytearray()
    try:
        async with (
            asyncio.timeout(REQUEST_DEADLINE_SECONDS),
            client.stream(
                "GET",
                url,
                headers={"Accept-Encoding": "identity"},
                timeout=REQUEST_TIMEOUT,
                follow_redirects=False,
            ) as response,
        ):
            if response.status_code != 200:
                raise FetchFailed(document, f"HTTP status {response.status_code}")
            if response.headers.get("content-encoding", "identity") != "identity":
                raise FetchFailed(document, "the reply is compressed")
            async for piece in response.aiter_bytes():
                body += piece
                if len(body) > limit:
                    if pinned:
                        raise ChangedFile(document, "is larger than the manifest says")
                    raise FetchFailed(document, f"is over {limit} bytes")
    except httpx.HTTPError as error:
        raise FetchFailed(document, type(error).__name__) from None
    except TimeoutError:
        raise FetchFailed(document, "took longer than the deadline") from None
    if not body:
        raise FetchFailed(document, "is empty")
    return bytes(body)


def _write(target: Path, name: str, content: bytes) -> None:
    """Write `content` to `target/name` so the name only ever holds all of it."""
    partial = target / PARTIAL_FILE
    final = target / name
    try:
        final.parent.mkdir(parents=True, exist_ok=True)
        if final.is_symlink():
            final.unlink()
        partial.write_bytes(content)
        partial.replace(final)
    except OSError:
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)
        raise InvalidPublicCorpus(f"{name} cannot be written") from None


def _read_json(path: Path, name: str) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError, RecursionError:
        raise InvalidPublicCorpus(f"{name} cannot be read as JSON") from None


def _object(value: object, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvalidPublicCorpus(f"{name} must be an object")
    return value  # pyright: ignore[reportUnknownVariableType]


def _corpus(value: object) -> str:
    if not isinstance(value, str) or not _CORPUS.fullmatch(value):
        raise InvalidPublicCorpus("corpus must be lowercase words joined by hyphens")
    return value


def _repository(value: object) -> str:
    if not isinstance(value, str) or not _REPOSITORY.fullmatch(value):
        raise InvalidPublicCorpus(
            "repository must be https://github.com/<owner>/<name>"
        )
    return value


def _commit(value: object) -> str:
    if not isinstance(value, str) or not _COMMIT.fullmatch(value):
        raise InvalidPublicCorpus("commit must be a full 40-character commit hash")
    return value


def _license(value: object) -> LicenseTerms:
    fields = _object(value, "the license")
    license_id, file, attribution = (
        fields.get("license"),
        fields.get("file"),
        fields.get("attribution"),
    )
    if not isinstance(license_id, str) or license_id not in APPROVED_LICENSES:
        raise UnapprovedLicense("the license is not on the approved list")
    if not isinstance(file, str) or not _LICENSE_FILE.fullmatch(file):
        raise InvalidPublicCorpus("the license file must be a top-level file name")
    # Compared ignoring case: macOS treats `en` and `EN` as one name.
    if file.casefold() in {name.casefold() for name in _RESERVED}:
        raise InvalidPublicCorpus("the license file name is reserved")
    # `isprintable` is False for line breaks, control characters, and lone
    # surrogates, which UTF-8 cannot hold.
    if (
        not isinstance(attribution, str)
        or not attribution.strip()
        or not attribution.isprintable()
        or len(attribution) > MAX_ATTRIBUTION_CHARACTERS
    ):
        raise InvalidPublicCorpus("the attribution must be one line of printable text")
    return LicenseTerms(license_id=license_id, file=file, attribution=attribution)


def _hash(value: object, document: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise InvalidPublicCorpus(f"{document}: sha256 must be 64 lowercase hex digits")
    return value


def _size(value: object, document: str) -> int:
    if type(value) is not int or not 0 < value <= MAX_FILE_BYTES:
        raise InvalidPublicCorpus(
            f"{document}: size_bytes must be 1 to {MAX_FILE_BYTES}"
        )
    return value


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
