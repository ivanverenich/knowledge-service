"""Tests for the public Kubernetes evaluation corpus (M10-T03).

The repository here is a dictionary served by `httpx.MockTransport`; no test
calls the network except the one marked `live`.
"""

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from knowledge_service import evaluation_public_corpus
from knowledge_service.evaluation_public_corpus import (
    ATTRIBUTION_FILE,
    MAX_DOCUMENTS,
    PARTIAL_FILE,
    ChangedFile,
    FetchFailed,
    InvalidPublicCorpus,
    Manifest,
    MissingFile,
    UnapprovedLicense,
    UnexpectedFile,
    build_manifest,
    check_snapshot,
    fetch_snapshot,
    load_manifest,
    load_selection,
    manifest_text,
)

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "0123456789abcdef0123456789abcdef01234567"
BASE = f"https://raw.githubusercontent.com/kubernetes/website/{COMMIT}/"
SELECTION: dict[str, Any] = {
    "corpus": "kubernetes-docs-en-uk",
    "repository": "https://github.com/kubernetes/website",
    "commit": COMMIT,
    "license": {
        "license": "CC-BY-4.0",
        "file": "LICENSE",
        "attribution": "Kubernetes Documentation by The Kubernetes Authors, CC BY 4.0.",
    },
    "pages": [
        "concepts/workloads/pods/init-containers.md",
        "concepts/overview/components.md",
    ],
}
MARKER = "MARKER-PAGE-TEXT-7f3a"


def _repository() -> dict[str, bytes]:
    return {
        "LICENSE": b"Attribution 4.0 International\n",
        "content/en/docs/concepts/overview/components.md": b"# Components\n",
        "content/uk/docs/concepts/overview/components.md": "# Компоненти\n".encode(),
        "content/en/docs/concepts/workloads/pods/init-containers.md": (
            f"# Init containers\n{MARKER}\n".encode()
        ),
        "content/uk/docs/concepts/workloads/pods/init-containers.md": (
            "# Init-контейнери\n".encode()
        ),
    }


class Server:
    """A fake raw.githubusercontent.com that records every request."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files
        self.requests: list[str] = []
        self.respond: Callable[[str], httpx.Response] | None = None

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        assert request.headers["accept-encoding"] == "identity"
        if self.respond is not None:
            return self.respond(url)
        if not url.startswith(BASE) or url[len(BASE) :] not in self.files:
            return httpx.Response(404)
        return httpx.Response(200, content=self.files[url[len(BASE) :]])

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))


def _write_json(path: Path, value: object) -> Path:
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


async def _manifest(tmp_path: Path, server: Server) -> Manifest:
    selection = load_selection(_write_json(tmp_path / "selection.json", SELECTION))
    async with server.client() as client:
        manifest = await build_manifest(selection, client)
    path = tmp_path / "manifest.json"
    path.write_text(manifest_text(manifest), encoding="utf-8")
    server.requests.clear()
    return load_manifest(path)


async def _fetch(manifest: Manifest, target: Path, server: Server) -> tuple[int, int]:
    async with server.client() as client:
        report = await fetch_snapshot(manifest, target, client)
    return report.downloaded, report.reused


# --- selection -------------------------------------------------------------


def test_selection_is_read_and_pages_sorted(tmp_path: Path) -> None:
    selection = load_selection(_write_json(tmp_path / "s.json", SELECTION))

    assert selection.pages == (
        "concepts/overview/components.md",
        "concepts/workloads/pods/init-containers.md",
    )
    assert selection.license.license_id == "CC-BY-4.0"


def test_selection_refuses_an_unapproved_license(tmp_path: Path) -> None:
    selection = {
        **SELECTION,
        "license": {**SELECTION["license"], "license": "CC-BY-NC-4.0"},
    }

    with pytest.raises(UnapprovedLicense):
        load_selection(_write_json(tmp_path / "s.json", selection))


@pytest.mark.parametrize(
    "page",
    [
        "../../../LICENSE.md",
        "concepts/../secret.md",
        "/etc/passwd.md",
        "images/logo.png",
        "concepts/Pods.md",
        "concepts/pods.md\n",
        "",
    ],
)
def test_selection_refuses_a_page_outside_the_docs(tmp_path: Path, page: str) -> None:
    selection = {**SELECTION, "pages": [page]}

    with pytest.raises(InvalidPublicCorpus, match="lowercase path"):
        load_selection(_write_json(tmp_path / "s.json", selection))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"commit": "main"}, "40-character"),
        ({"repository": "https://example.com/kubernetes/website"}, "github.com"),
        ({"pages": ["concepts/a.md", "concepts/a.md"]}, "twice"),
        ({"pages": [f"p{n}.md" for n in range(MAX_DOCUMENTS)]}, "over"),
        ({"pages": []}, "non-empty"),
    ],
)
def test_selection_refuses_a_broken_rule(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    with pytest.raises(InvalidPublicCorpus, match=message):
        load_selection(_write_json(tmp_path / "s.json", {**SELECTION, **change}))


@pytest.mark.parametrize(
    "attribution",
    ["Credit \ud800", "Credit\r# injected heading", "Credit\tTab", "x" * 301, "  "],
)
def test_selection_refuses_an_attribution_that_is_not_one_printable_line(
    tmp_path: Path, attribution: str
) -> None:
    selection = {
        **SELECTION,
        "license": {**SELECTION["license"], "attribution": attribution},
    }

    with pytest.raises(InvalidPublicCorpus, match="printable"):
        load_selection(_write_json(tmp_path / "s.json", selection))


@pytest.mark.parametrize(
    "file", ["attribution.md", "ATTRIBUTION.md", "EN", "Uk", ".partial"]
)
def test_selection_refuses_a_license_file_named_like_a_snapshot_entry(
    tmp_path: Path, file: str
) -> None:
    selection = {**SELECTION, "license": {**SELECTION["license"], "file": file}}

    with pytest.raises(InvalidPublicCorpus):
        load_selection(_write_json(tmp_path / "s.json", selection))


def test_deeply_nested_json_is_a_typed_refusal(tmp_path: Path) -> None:
    path = tmp_path / "deep.json"
    path.write_text("[" * 300_000 + "]" * 300_000, encoding="utf-8")

    with pytest.raises(InvalidPublicCorpus, match="JSON"):
        load_manifest(path)
    with pytest.raises(InvalidPublicCorpus, match="JSON"):
        load_selection(path)


# --- manifest --------------------------------------------------------------


async def test_manifest_pins_every_page_in_both_languages(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)

    assert [pinned.document for pinned in manifest.documents] == [
        "kubernetes/en/concepts/overview/components.md",
        "kubernetes/en/concepts/workloads/pods/init-containers.md",
        "kubernetes/uk/concepts/overview/components.md",
        "kubernetes/uk/concepts/workloads/pods/init-containers.md",
    ]
    content = _repository()["content/uk/docs/concepts/overview/components.md"]
    uk = manifest.documents[2]
    assert uk.sha256 == hashlib.sha256(content).hexdigest()
    assert uk.size_bytes == len(content)
    assert (
        manifest.license_file.sha256
        == hashlib.sha256(b"Attribution 4.0 International\n").hexdigest()
    )


async def test_manifest_text_is_the_same_for_the_same_repository(
    tmp_path: Path,
) -> None:
    selection = load_selection(_write_json(tmp_path / "s.json", SELECTION))
    texts: list[str] = []
    for _ in range(2):
        async with Server(_repository()).client() as client:
            texts.append(manifest_text(await build_manifest(selection, client)))

    assert texts[0] == texts[1]
    assert texts[0].isascii()
    assert MARKER not in texts[0]


async def test_building_a_manifest_refuses_a_missing_page(tmp_path: Path) -> None:
    files = _repository()
    del files["content/uk/docs/concepts/overview/components.md"]
    selection = load_selection(_write_json(tmp_path / "s.json", SELECTION))

    async with Server(files).client() as client:
        with pytest.raises(FetchFailed) as caught:
            await build_manifest(selection, client)

    assert caught.value.document == "kubernetes/uk/concepts/overview/components.md"
    assert "404" in str(caught.value)


def _entry_change(manifest: dict[str, Any], key: str, value: object) -> dict[str, Any]:
    first = {**manifest["documents"][0], key: value}
    return {**manifest, "documents": [first, *manifest["documents"][1:]]}


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("page", "../../../../etc/passwd.md", "lowercase path"),
        ("language", "ru", "language"),
        ("document", "kubernetes/en/other.md", "document must be"),
        ("license", "MIT", "no license of the inventory"),
        ("sha256", "ABC", "sha256"),
        ("size_bytes", True, "size_bytes"),
        ("size_bytes", 0, "size_bytes"),
    ],
)
async def test_manifest_refuses_an_entry_that_breaks_a_rule(
    tmp_path: Path, key: str, value: object, message: str
) -> None:
    await _manifest(tmp_path, Server(_repository()))
    recorded = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))

    with pytest.raises(InvalidPublicCorpus, match=message):
        load_manifest(
            _write_json(tmp_path / "bad.json", _entry_change(recorded, key, value))
        )


async def test_manifest_refuses_an_unapproved_license(tmp_path: Path) -> None:
    await _manifest(tmp_path, Server(_repository()))
    recorded = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    recorded["licenses"][0]["license"] = "CC-BY-SA-4.0"

    with pytest.raises(UnapprovedLicense):
        load_manifest(_write_json(tmp_path / "bad.json", recorded))


@pytest.mark.parametrize("version", [True, 1.0, "1", 2])
async def test_manifest_refuses_another_version(
    tmp_path: Path, version: object
) -> None:
    await _manifest(tmp_path, Server(_repository()))
    recorded = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))

    with pytest.raises(InvalidPublicCorpus, match="version"):
        load_manifest(
            _write_json(
                tmp_path / "bad.json", {**recorded, "manifest_version": version}
            )
        )


async def test_building_a_manifest_refuses_an_empty_page(tmp_path: Path) -> None:
    files = _repository()
    files["content/uk/docs/concepts/overview/components.md"] = b""
    selection = load_selection(_write_json(tmp_path / "s.json", SELECTION))

    async with Server(files).client() as client:
        with pytest.raises(FetchFailed, match="empty"):
            await build_manifest(selection, client)


def test_committed_manifest_matches_the_committed_selection() -> None:
    folder = ROOT / "datasets/public-corpus"
    selection = load_selection(folder / "selection.json")
    manifest = load_manifest(folder / "manifest.json")

    assert (manifest.corpus, manifest.repository, manifest.commit) == (
        selection.corpus,
        selection.repository,
        selection.commit,
    )
    assert manifest.license == selection.license
    assert sorted(pinned.document for pinned in manifest.documents) == sorted(
        f"kubernetes/{language}/{page}"
        for page in selection.pages
        for language in ("en", "uk")
    )
    text = (folder / "manifest.json").read_text(encoding="utf-8")
    assert manifest_text(json.loads(text)) == text


# --- fetch -----------------------------------------------------------------


async def test_fetch_rebuilds_the_snapshot_and_its_attribution(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"

    assert await _fetch(manifest, target, server) == (5, 0)

    assert (
        target / "uk/concepts/overview/components.md"
    ).read_bytes() == _repository()["content/uk/docs/concepts/overview/components.md"]
    assert (target / "LICENSE").read_bytes() == b"Attribution 4.0 International\n"
    attribution = (target / ATTRIBUTION_FILE).read_text(encoding="utf-8")
    assert COMMIT in attribution
    assert "CC-BY-4.0" in attribution
    assert "`uk/concepts/overview/components.md`" in attribution
    check_snapshot(manifest, target)


async def test_a_second_fetch_downloads_nothing(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    server.requests.clear()

    assert await _fetch(manifest, target, server) == (0, 5)
    assert server.requests == []


async def test_fetch_asks_only_for_the_pinned_commit(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    await _fetch(manifest, tmp_path / "snapshot", server)

    assert len(server.requests) == 5
    assert all(url.startswith(BASE) for url in server.requests)


# One letter swapped for another of the same size, one letter dropped, one added.
@pytest.mark.parametrize(
    "changed", ["# Компонента\n", "# Компонент\n", "# Компоненти!\n"]
)
async def test_a_changed_upstream_file_is_refused_and_not_written(
    tmp_path: Path, changed: str
) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    page = "content/uk/docs/concepts/overview/components.md"
    server.files[page] = changed.encode()
    target = tmp_path / "snapshot"

    with pytest.raises(ChangedFile) as caught:
        await _fetch(manifest, target, server)

    assert caught.value.document == "kubernetes/uk/concepts/overview/components.md"
    assert not (target / "uk/concepts/overview/components.md").exists()
    assert not (target / PARTIAL_FILE).exists()
    assert not (target / ATTRIBUTION_FILE).exists()


async def test_a_body_longer_than_pinned_stops_reading(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    sent = 0

    async def endless() -> AsyncIterator[bytes]:
        nonlocal sent
        while True:
            sent += 1024
            yield b"x" * 1024

    server.respond = lambda url: httpx.Response(200, content=endless())

    with pytest.raises(ChangedFile, match="larger"):
        await _fetch(manifest, tmp_path / "snapshot", server)

    assert sent <= manifest.license_file.size_bytes + 1024


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404),
        httpx.Response(500),
        httpx.Response(301, headers={"location": "https://example.com/LICENSE"}),
        httpx.Response(200, content=b"x", headers={"content-encoding": "gzip"}),
    ],
)
async def test_fetch_refuses_a_reply_that_is_not_the_file(
    tmp_path: Path, response: httpx.Response
) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    server.respond = lambda url: response

    with pytest.raises(FetchFailed) as caught:
        await _fetch(manifest, tmp_path / "snapshot", server)

    assert caught.value.document == "LICENSE"
    assert len(server.requests) == 1


async def test_a_timeout_is_a_typed_failure(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)

    def time_out(url: str) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    server.respond = time_out

    with pytest.raises(FetchFailed, match="ReadTimeout"):
        await _fetch(manifest, tmp_path / "snapshot", server)


async def test_a_trickling_download_stops_at_the_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    monkeypatch.setattr(evaluation_public_corpus, "REQUEST_DEADLINE_SECONDS", 0.2)

    async def trickle() -> AsyncIterator[bytes]:
        while True:
            await asyncio.sleep(0.05)
            yield b""

    server.respond = lambda url: httpx.Response(200, content=trickle())

    with pytest.raises(FetchFailed, match="deadline"):
        await _fetch(manifest, tmp_path / "snapshot", server)


async def test_an_interrupted_fetch_resumes_where_it_stopped(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    broken = BASE + "content/en/docs/concepts/workloads/pods/init-containers.md"
    server.respond = lambda url: (
        httpx.Response(503)
        if url == broken
        else httpx.Response(200, content=server.files[url[len(BASE) :]])
    )
    with pytest.raises(FetchFailed):
        await _fetch(manifest, target, server)
    assert not (target / PARTIAL_FILE).exists()
    server.respond = None
    server.requests.clear()

    assert await _fetch(manifest, target, server) == (3, 2)
    check_snapshot(manifest, target)


async def test_a_leftover_partial_file_is_removed(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    target.mkdir()
    (target / PARTIAL_FILE).write_bytes(b"half a page")

    await _fetch(manifest, target, server)

    assert not (target / PARTIAL_FILE).exists()


async def test_an_edited_local_file_is_downloaded_again(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    local = target / "en/concepts/overview/components.md"
    local.write_bytes(b"# Edited by hand\n")

    with pytest.raises(ChangedFile):
        check_snapshot(manifest, target)
    assert await _fetch(manifest, target, server) == (1, 4)
    assert local.read_bytes() == b"# Components\n"


async def test_a_symbolic_link_is_replaced_and_its_target_untouched(
    tmp_path: Path,
) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    outside = tmp_path / "outside.md"
    outside.write_bytes(b"# Components\n")
    local = target / "en/concepts/overview/components.md"
    local.unlink()
    local.symlink_to(outside)

    with pytest.raises(ChangedFile):
        check_snapshot(manifest, target)
    await _fetch(manifest, target, server)

    assert not local.is_symlink()
    assert outside.read_bytes() == b"# Components\n"


async def test_an_unlisted_file_is_refused_before_any_download(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    (target / "en").mkdir(parents=True)
    (target / "en/notes.md").write_text("mine", encoding="utf-8")

    with pytest.raises(UnexpectedFile) as caught:
        await _fetch(manifest, target, server)

    assert caught.value.document == "en/notes.md"
    assert server.requests == []


async def test_a_partial_folder_is_a_typed_refusal(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    (target / PARTIAL_FILE).mkdir(parents=True)

    with pytest.raises(InvalidPublicCorpus, match="folder"):
        await _fetch(manifest, target, server)
    assert server.requests == []


async def test_a_target_that_is_a_file_is_a_typed_refusal(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    target.write_text("not a folder", encoding="utf-8")

    with pytest.raises(InvalidPublicCorpus):
        await _fetch(manifest, target, server)


async def test_an_unreadable_file_is_downloaded_again(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    local = target / "en/concepts/overview/components.md"
    local.chmod(0)

    with pytest.raises(ChangedFile):
        check_snapshot(manifest, target)
    assert await _fetch(manifest, target, server) == (1, 4)
    assert local.read_bytes() == b"# Components\n"


async def test_a_file_in_an_unreadable_folder_cannot_pass(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    hidden = target / "en/hidden"
    hidden.mkdir()
    (hidden / "notes.md").write_text("mine", encoding="utf-8")
    hidden.chmod(0)
    try:
        with pytest.raises(InvalidPublicCorpus, match="listed"):
            check_snapshot(manifest, target)
    finally:
        hidden.chmod(0o700)


async def test_check_names_a_missing_file(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    (target / "uk/concepts/workloads/pods/init-containers.md").unlink()

    with pytest.raises(MissingFile) as caught:
        check_snapshot(manifest, target)

    assert (
        caught.value.document
        == "kubernetes/uk/concepts/workloads/pods/init-containers.md"
    )


async def test_errors_never_repeat_page_text(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    page = "content/en/docs/concepts/workloads/pods/init-containers.md"
    server.files[page] = f"# Init container!\n{MARKER}\n".encode()

    with pytest.raises(ChangedFile) as caught:
        await _fetch(manifest, tmp_path / "snapshot", server)

    assert MARKER not in str(caught.value)
    assert MARKER not in repr(manifest)


@pytest.mark.live
async def test_the_committed_manifest_rebuilds_from_github(tmp_path: Path) -> None:
    manifest = load_manifest(ROOT / "datasets/public-corpus/manifest.json")

    async with httpx.AsyncClient() as client:
        report = await fetch_snapshot(manifest, tmp_path / "snapshot", client)

    assert report.downloaded == len(manifest.files)
    check_snapshot(manifest, tmp_path / "snapshot")
