"""Unit tests for the private Confluence corpus import (M10-T02).

Every page here is invented; none comes from the private export.
"""
# ruff: noqa: RUF001

import json
import os
import time
import unicodedata
from pathlib import Path

import pytest

from knowledge_service.evaluation_corpus import (
    ChangedDocument,
    CorpusAccess,
    ExportSource,
    InvalidExport,
    MissingDocument,
    UnexpectedDocument,
    UnmappedSection,
    build_manifest,
    check_export,
    manifest_text,
    read_export,
    select_documents,
    shingles,
    visible_text,
)

ISSUER = "http://localhost:8180/realms/knowledge-service"
ACCESS = CorpusAccess(issuer=ISSUER, sections={"20": "payments", "30": "loans"})
# A Latin field name with a Cyrillic capital Es (U+0421) inside, and a no-break space.
MIXED = "doc" + chr(0x0421) + "ontract"
NO_BREAK = chr(0x00A0)


def _front_matter(page_id: str, parent: str | None, title: str, version: str) -> str:
    fields = {
        "title": title,
        "source_url": f"https://wiki.example/pages/{page_id}",
        "page_id": page_id,
        "page_version": version,
        "exported_at": "2026-12-03T11:01:05.203Z",
        "language": "uk",
        "parent_page_id": parent,
        "breadcrumbs": ["Root"],
    }
    lines = "".join(f"{key}: {json.dumps(value)}\n" for key, value in fields.items())
    return f"---\n{lines}---\n"


def _page(
    directory: Path,
    page_id: str,
    body: str,
    *,
    parent: str | None = "10",
    title: str = "Some page title",
    version: str = "1",
) -> Path:
    path = directory / f"page-{page_id}.md"
    path.write_text(_front_matter(page_id, parent, title, version) + body)
    return path


LONG = " ".join(["word"] * 60)


@pytest.fixture
def export(tmp_path: Path) -> Path:
    directory = tmp_path / "confluence"
    directory.mkdir()
    _page(directory, "10", "\n<!-- container only -->\n", parent=None)
    _page(directory, "20", "\n<!-- section page -->\n")
    _page(
        directory,
        "21",
        f"\n# Rule\n\nUse {MIXED} for{NO_BREAK}the contract. {LONG}\n",
        parent="20",
    )
    _page(directory, "22", "\nA short use case.\n", parent="20")
    _page(directory, "30", f"\n{LONG}\n", title="ВИДАЛИТИ old copy")
    (directory / "REPORT.md").write_text("# Not a page\n")
    return directory


@pytest.fixture
def addon(tmp_path: Path) -> Path:
    directory = tmp_path / "addon"
    (directory / "public").mkdir(parents=True)
    (directory / "loans").mkdir()
    (directory / "public/twin.md").write_text("# Twin\n\nPublic limit.\n")
    (directory / "loans/twin.md").write_text("# Twin\n\nPrivate limit.\n")
    (directory / "README.md").write_text("# Not a page\n")
    return directory


def test_front_matter_is_cut_off_and_the_text_kept_exactly(export: Path) -> None:
    pages = {page.page_id: page for page in read_export(export)}

    page = pages["21"]
    assert page.text == (f"# Rule\n\nUse {MIXED} for{NO_BREAK}the contract. {LONG}\n")
    assert (page.page_version, page.parent_page_id) == (1, "20")
    assert "wiki.example" not in page.text
    assert "Some page title" not in repr(page)


def test_line_endings_become_newlines_and_nothing_else_changes(export: Path) -> None:
    path = _page(export, "23", "", parent="20")
    path.write_bytes(path.read_bytes() + f"\r\nOne{NO_BREAK}line\r\n\r\n".encode())

    page = next(page for page in read_export(export) if page.page_id == "23")

    assert page.text == f"One{NO_BREAK}line\n"


def test_containers_are_excluded_and_stubs_and_stale_copies_flagged(
    export: Path,
) -> None:
    documents, excluded = select_documents(read_export(export), ACCESS)

    flags = {d.page.page_id: (d.group, d.stub, d.stale) for d in documents}
    assert excluded == ("10", "20")
    assert flags == {
        "21": ("payments", False, False),
        "22": ("payments", True, False),
        "30": ("loans", False, True),
    }


def test_a_page_under_no_named_section_is_refused(export: Path) -> None:
    _page(export, "40", f"\n{LONG}\n", parent="10")

    with pytest.raises(UnmappedSection) as raised:
        select_documents(read_export(export), ACCESS)
    assert raised.value.page_id == "40"


def test_a_parent_cycle_ends_as_unmapped(tmp_path: Path) -> None:
    _page(tmp_path, "50", "\ntext\n", parent="51")
    _page(tmp_path, "51", "\ntext\n", parent="50")

    with pytest.raises(UnmappedSection):
        select_documents(read_export(tmp_path), ACCESS)


@pytest.mark.parametrize(
    "front_matter",
    [
        "no front matter at all\n",
        "---\ntitle: not json\n---\n",
        '---\ntitle: "A"\n---\n',
        '---\nsecret: "x"\n---\n',
    ],
)
def test_malformed_front_matter_is_refused_without_naming_the_file(
    tmp_path: Path, front_matter: str
) -> None:
    (tmp_path / "private-title-slug.md").write_text(front_matter)

    with pytest.raises(InvalidExport) as raised:
        read_export(tmp_path)
    assert "private-title-slug" not in str(raised.value)
    assert "page file 1" in str(raised.value)


def test_the_manifest_is_the_same_bytes_for_the_same_export(
    export: Path, addon: Path
) -> None:
    first = manifest_text(build_manifest(read_export(export), ACCESS, addon))
    second = manifest_text(build_manifest(read_export(export), ACCESS, addon))

    assert first == second
    assert first.isascii()
    for private in ("Some page title", "wiki.example", "Rule", "Public limit"):
        assert private.casefold() not in first.casefold()


def test_an_edited_page_is_refused_by_name(
    export: Path, addon: Path, tmp_path: Path
) -> None:
    committed = tmp_path / "manifest.json"
    committed.write_text(
        manifest_text(build_manifest(read_export(export), ACCESS, addon))
    )
    _page(export, "22", "\nA short use case, edited.\n", parent="20")

    with pytest.raises(ChangedDocument) as raised:
        check_export(build_manifest(read_export(export), ACCESS, addon), committed)
    assert raised.value.document == "confluence/22"
    assert "size_bytes" in str(raised.value)
    assert "text_sha256" in str(raised.value)


def test_a_new_version_with_the_same_text_is_still_a_change(
    export: Path, addon: Path, tmp_path: Path
) -> None:
    committed = tmp_path / "manifest.json"
    committed.write_text(
        manifest_text(build_manifest(read_export(export), ACCESS, addon))
    )
    _page(export, "22", "\nA short use case.\n", parent="20", version="2")

    with pytest.raises(ChangedDocument, match="page_version changed"):
        check_export(build_manifest(read_export(export), ACCESS, addon), committed)


def test_added_and_removed_pages_are_refused_by_name(
    export: Path, addon: Path, tmp_path: Path
) -> None:
    committed = tmp_path / "manifest.json"
    committed.write_text(
        manifest_text(build_manifest(read_export(export), ACCESS, addon))
    )
    _page(export, "24", f"\n{LONG}\n", parent="20")

    with pytest.raises(UnexpectedDocument) as added:
        check_export(build_manifest(read_export(export), ACCESS, addon), committed)
    assert added.value.document == "confluence/24"

    (export / "page-24.md").unlink()
    (export / "page-22.md").unlink()
    with pytest.raises(MissingDocument) as removed:
        check_export(build_manifest(read_export(export), ACCESS, addon), committed)
    assert removed.value.document == "confluence/22"


def test_an_edited_addon_page_is_refused_by_name(
    export: Path, addon: Path, tmp_path: Path
) -> None:
    committed = tmp_path / "manifest.json"
    committed.write_text(
        manifest_text(build_manifest(read_export(export), ACCESS, addon))
    )
    (addon / "loans/twin.md").write_text("# Twin\n\nAnother limit.\n")

    with pytest.raises(ChangedDocument) as raised:
        check_export(build_manifest(read_export(export), ACCESS, addon), committed)
    assert raised.value.document == "addon/loans/twin.md"


def test_an_addon_folder_must_be_a_known_group(export: Path, addon: Path) -> None:
    (addon / "secret-group").mkdir()
    (addon / "secret-group/page.md").write_text("# Page\n")

    with pytest.raises(InvalidExport, match="secret-group"):
        build_manifest(read_export(export), ACCESS, addon)


async def test_the_source_offers_each_document_to_its_one_group(export: Path) -> None:
    documents, _ = select_documents(read_export(export), ACCESS)
    source = ExportSource(documents)

    first = await source.fetch_page(checkpoint=None, page_size=2)
    rest = await source.fetch_page(checkpoint=first.next_checkpoint, page_size=2)

    records = first.records + rest.records
    assert [record.external_id for record in records] == ["21", "22", "30"]
    assert rest.next_checkpoint is None
    assert [r.access.principals for r in records if r.access] == [
        ("group:payments",),
        ("group:payments",),
        ("group:loans",),
    ]
    assert records[0].content is not None
    assert MIXED.encode() in records[0].content


def test_the_directory_maps_each_group_to_its_path() -> None:
    directory = ACCESS.principal_directory()

    assert dict(directory.groups) == {"loans": "/loans", "payments": "/payments"}


@pytest.mark.parametrize("group", ["", "a/b", "with~tilde", " spaced"])
def test_an_invalid_group_name_is_refused(group: str) -> None:
    with pytest.raises(InvalidExport):
        CorpusAccess(issuer=ISSUER, sections={"20": group})


def _pinned(export: Path, addon: Path, tmp_path: Path) -> Path:
    committed = tmp_path / "manifest.json"
    committed.write_text(
        manifest_text(build_manifest(read_export(export), ACCESS, addon))
    )
    return committed


@pytest.mark.parametrize(
    "extra", ["loans/notes.txt", "loans/sub/deep.md", "loans/UPPER.MD"]
)
def test_an_addon_file_ingestion_would_read_unpinned_is_refused(
    export: Path, addon: Path, extra: str
) -> None:
    (addon / extra).parent.mkdir(parents=True, exist_ok=True)
    (addon / extra).write_text("# Extra\n")

    with pytest.raises(InvalidExport, match="is not a page"):
        build_manifest(read_export(export), ACCESS, addon)


def test_a_changed_citation_link_is_a_change(
    export: Path, addon: Path, tmp_path: Path
) -> None:
    committed = _pinned(export, addon, tmp_path)
    path = export / "page-22.md"
    path.write_text(path.read_text().replace("wiki.example/pages/22", "evil.example/x"))

    with pytest.raises(ChangedDocument, match="source_url_sha256"):
        check_export(build_manifest(read_export(export), ACCESS, addon), committed)


def test_a_changed_export_time_is_a_change(
    export: Path, addon: Path, tmp_path: Path
) -> None:
    committed = _pinned(export, addon, tmp_path)
    path = export / "page-22.md"
    path.write_text(path.read_text().replace("2026-12-03T11", "2021-12-03T11"))

    with pytest.raises(ChangedDocument, match="exported_at"):
        check_export(build_manifest(read_export(export), ACCESS, addon), committed)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_an_unreadable_page_is_refused_without_its_file_name(export: Path) -> None:
    secret = export / "secret-page-title.md"
    secret.write_text("x")
    secret.chmod(0)
    try:
        with pytest.raises(InvalidExport, match="cannot be read") as raised:
            read_export(export)
    finally:
        secret.chmod(0o600)
    assert "secret" not in str(raised.value)
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__


def test_a_title_json_spells_as_a_lone_surrogate_is_refused(tmp_path: Path) -> None:
    path = _page(tmp_path, "21", "text\n", parent="20")
    path.write_text(path.read_text().replace('"Some page', '"\\ud800 Some page'))

    with pytest.raises(InvalidExport, match="title is not valid text"):
        read_export(tmp_path)


@pytest.mark.parametrize("content", ["[]", "null", '"text"'])
def test_a_manifest_that_is_no_object_is_refused(
    export: Path, addon: Path, tmp_path: Path, content: str
) -> None:
    committed = tmp_path / "manifest.json"
    committed.write_text(content)

    with pytest.raises(InvalidExport, match="must be an object"):
        check_export(build_manifest(read_export(export), ACCESS, addon), committed)


@pytest.mark.parametrize("opener", ["<!--", "<a", "<"])
def test_unclosed_openers_cost_linear_time(opener: str) -> None:
    hostile = opener * 200_000 + " word"

    started = time.perf_counter()
    visible = visible_text(hostile)

    assert time.perf_counter() - started < 1.0
    assert visible == ""


def test_visible_text_drops_comments_and_tags_only() -> None:
    assert visible_text("a<!-- b -->c<td>d</td>e") == "a c d e"


# "й" and "ї" decompose under NFD; the others stay one character.
QUOTE = "мій рахунок їде через шість сім вісім днів"
SOFT_HYPHEN, ZERO_WIDTH = chr(0x00AD), chr(0x200B)


@pytest.mark.parametrize(
    "copy",
    [
        QUOTE.upper(),
        "<td>" + "</td><td>".join(QUOTE.split()) + "</td>",
        "**" + QUOTE.replace(" ", "** **") + "**",
        unicodedata.normalize("NFD", QUOTE),
        QUOTE.replace("рахунок", "рах" + SOFT_HYPHEN + "унок"),
        QUOTE.replace("сім", "с" + ZERO_WIDTH + "ім"),
        "if a < b:\n    x = '" + QUOTE + "'  # -> b",
    ],
)
def test_a_retyped_quote_still_shares_a_shingle(copy: str) -> None:
    private = shingles(QUOTE)

    assert private & (shingles(copy) | shingles(copy, keep_markup=True))
