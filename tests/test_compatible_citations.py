"""The sources an OpenAI client sees under an Answer, read as Markdown.

Open WebUI renders an assistant message as Markdown, so these tests parse
the rendered list with a CommonMark parser and look at what a reader could
click: only a checked web link may become a link, and no title, heading,
or location can become a link, an image, or HTML.
"""

import re
from typing import Final

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from markdown_it import MarkdownIt
from markdown_it.token import Token

from knowledge_service.answering.citations import CitationPayload
from knowledge_service.compatibility.citations import (
    sources_section,
    web_link,
    with_sources,
)
from knowledge_service.ingestion.provenance import display_text
from knowledge_service.language import Language

DOCUMENT_ID: Final = "00000000-0000-0000-0000-000000002001"
WIKI: Final = "https://wiki.example.com/spaces/HR/pages/42"
MARKDOWN: Final = MarkdownIt("commonmark")
# A closing parenthesis or bracket after an odd number of backslashes:
# Open WebUI would read it as the end of math.
MATH_CLOSER: Final = re.compile(r"(?<!\\)(?:\\\\)*\\[)\]]")
# The one escaped `)` allowed: right after the digits that start an item,
# where it stops `1) Intro` opening a list and no `\\(` can come before it.
LIST_MARKER_ESCAPE: Final = re.compile(r"^([0-9]+\. )[0-9]{1,9}\\\)", re.MULTILINE)
# A bare bracket right after a backslash shown as text.
BACKSLASH_BRACKET: Final = re.compile(r"\\\\[\[\]]")


def cited(
    title: str = "Leave policy",
    heading_path: str | None = "Leave policy > Annual leave",
    source_link: str | None = f"{WIKI}#offset=0-120",
    evidence_id: str = "E0000000a",
) -> CitationPayload:
    return CitationPayload(
        evidence_id=evidence_id,
        document_id=DOCUMENT_ID,
        title=title,
        heading_path=heading_path,
        source_link=source_link,
        excerpt="Every employee receives 24 days of leave.",
    )


def inline_tokens(markdown: str) -> list[Token]:
    """Every inline token of the rendered Markdown, nested ones included."""
    found: list[Token] = []
    for block in MARKDOWN.parse(markdown):
        found.append(block)
        found.extend(block.children or [])
    return found


def links(markdown: str) -> list[str]:
    """Where each link leads, as the renderer wrote it into the page."""
    return [
        str(token.attrs["href"])
        for token in inline_tokens(markdown)
        if token.type == "link_open"
    ]


def items(markdown: str) -> list[str]:
    """What a reader sees on each line of the list, as plain text."""
    shown: list[str] = []
    for block in MARKDOWN.parse(markdown):
        if block.type == "inline" and block.level == 3:
            shown.append(
                "".join(
                    child.content
                    for child in block.children or []
                    if child.type in ("text", "code_inline")
                )
            )
    return shown


def math_closer(markdown: str) -> re.Match[str] | None:
    """A backslash-closed `)` or `]` Open WebUI could read as the end of math."""
    return MATH_CLOSER.search(LIST_MARKER_ESCAPE.sub(r"\1", markdown))


def item_kinds(markdown: str) -> set[str]:
    """The kinds of token inside the list's items."""
    return {
        child.type
        for block in MARKDOWN.parse(markdown)
        if block.type == "inline" and block.level == 3
        for child in block.children or []
    }


def test_a_web_page_is_a_link_named_by_its_place() -> None:
    section = sources_section([cited()], Language.ENGLISH)

    destination = f"(<{WIKI}#offset=0-120>)"
    assert section == (
        f"\n\n**Sources**\n\n1. [Leave policy \\> Annual leave]{destination}"
    )
    assert links(section) == [MARKDOWN.normalizeLink(f"{WIKI}#offset=0-120")]


def test_a_file_path_is_shown_as_code_and_never_a_link() -> None:
    section = sources_section(
        [cited(source_link="handbook/leave.md#offset=0-40")], Language.ENGLISH
    )

    assert section.endswith(
        "1. Leave policy \\> Annual leave (` handbook/leave.md#offset=0-40 `)"
    )
    assert links(section) == []
    assert items(section) == [
        "Leave policy > Annual leave (handbook/leave.md#offset=0-40)"
    ]


def test_every_citation_is_listed_once_in_the_native_order() -> None:
    first = cited(title="B", heading_path=None, evidence_id="E0000000b")
    second = cited(title="A", heading_path=None, source_link=None)

    section = sources_section([first, second], Language.ENGLISH)

    assert items(section) == ["B", "A"]
    assert links(section) == [MARKDOWN.normalizeLink(f"{WIKI}#offset=0-120")]


def test_the_heading_is_in_the_readers_language() -> None:
    assert "**Джерела**" in sources_section([cited()], Language.UKRAINIAN)
    assert "**Sources**" in sources_section([cited()], Language.ENGLISH)


def test_no_citations_add_nothing() -> None:
    assert sources_section([], Language.ENGLISH) == ""


@pytest.mark.parametrize(
    ("title", "heading_path", "shown"),
    [
        ("Leave policy", "Leave policy > Annual leave", "Leave policy > Annual leave"),
        ("Leave policy", "Leave policy", "Leave policy"),
        ("Handbook", "Leave > Annual", "Handbook — Leave > Annual"),
        ("Handbook", None, "Handbook"),
        ("Leave", "Leave policy > Annual", "Leave — Leave policy > Annual"),
        ("", "Annual leave", "Annual leave"),
    ],
)
def test_the_title_is_not_repeated_by_its_headings(
    title: str, heading_path: str | None, shown: str
) -> None:
    section = sources_section(
        [cited(title=title, heading_path=heading_path, source_link=None)],
        Language.ENGLISH,
    )

    assert items(section) == [shown]


@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)",
        "data:text/html,<b>x</b>",
        "file:///etc/passwd",
        "mailto:hr@example.com",
        "ftp://files.example.com/leave.pdf",
        "HTTPS://wiki.example.com/page",
        "https://user:secret@wiki.example.com/page",
        "https://wiki.example.com/page?token=abc",
        "https://wiki.example.com/page#section-2",
        "https://wiki.example.com/page#offset=1-2#offset=3-4",
        "https://wiki.example.com/a page",
        "https://wiki.example.com/page>[x](https://evil.example)",
        "//evil.example/page",
        "https://xn--80ak6aa92e.com/page\u202e",
        "",
    ],
)
def test_a_link_a_reader_should_not_open_is_never_clickable(link: str) -> None:
    section = sources_section([cited(source_link=link)], Language.ENGLISH)

    assert web_link(link) is None
    assert links(section) == []
    assert not [
        token
        for token in inline_tokens(section)
        if token.type in ("image", "html_inline", "html_block")
    ]


@pytest.mark.parametrize(
    "link",
    [
        WIKI,
        f"{WIKI}#page=3",
        "http://localhost:8090/display/HR/Leave+policy",
        "https://[::1]:8443/pages/(draft)",
    ],
)
def test_a_checked_web_address_is_clickable(link: str) -> None:
    section = sources_section([cited(source_link=link)], Language.ENGLISH)

    assert links(section) == [MARKDOWN.normalizeLink(link)]


@pytest.mark.parametrize(
    "title",
    [
        "[click](https://evil.example)",
        "![tracker](https://evil.example/pixel.png)",
        "<img src=x onerror=alert(1)>",
        "<script>alert(1)</script>",
        "Visit www.evil.example or https://evil.example now",
        "**bold** _it_ `code` ~~gone~~",
        "# Heading\n- item\n> quote",
        "Leave &amp; sick days &#60;b&#62;",
        "back\\slash at the end\\",
        "1. looks like a list",
        "1) looks like a list too",
        "0)",
    ],
)
def test_a_title_is_shown_exactly_and_never_runs(title: str) -> None:
    section = sources_section(
        [cited(title=title, heading_path=None, source_link=None)], Language.ENGLISH
    )

    assert items(section) == [" ".join(title.split())]
    assert links(section) == []
    assert not item_kinds(section) & {
        "image",
        "html_inline",
        "html_block",
        "em_open",
        "strong_open",
        "s_open",
    }


@pytest.mark.parametrize(
    ("title", "shown"),
    [
        ("0)", "0\\)"),
        ("1) Intro (draft)", "1\\) Intro \\(draft)"),
        ("123456789) Nine digits", "123456789\\) Nine digits"),
        # Not a list marker, so left as it is.
        ("1234567890) Ten digits", "1234567890) Ten digits"),
        ("1)Intro", "1)Intro"),
        ("Part 1) Intro", "Part 1) Intro"),
    ],
)
def test_a_title_like_a_list_marker_stays_one_item(title: str, shown: str) -> None:
    # `1. 1) Intro` would open a list inside the list. Its `)` is escaped
    # only there, after the digits, where no `\\(` can open math before it.
    for heading_path, location in ((None, None), (None, "docs/a.md"), ("Setup", None)):
        section = sources_section(
            [cited(title=title, heading_path=heading_path, source_link=location)],
            Language.ENGLISH,
        )

        blocks = [token.type for token in MARKDOWN.parse(section)]
        assert blocks.count("list_item_open") == 1
        assert section.split("\n")[-1].startswith(f"1. {shown}")
        assert math_closer(section) is None
        assert items(section)[0].startswith(title)


@pytest.mark.parametrize(
    "title",
    [
        "Install (Linux)",
        "[draft] Leave policy",
        "Formula \\(x\\) and \\[y\\]",
        "C:\\Users\\(shared)",
    ],
)
def test_a_title_is_never_read_as_math(title: str) -> None:
    # Open WebUI reads `\\(...\\)` and `\\[...\\]` as math, so no closing
    # parenthesis or bracket may follow an escaping backslash. Nor is a
    # character reference written: Open WebUI shows `&#40;` as typed.
    for link in (None, WIKI):
        section = sources_section(
            [cited(title=title, heading_path="Setup (v2)", source_link=link)],
            Language.ENGLISH,
        )

        assert math_closer(section) is None
        if link is None:
            assert "&#" not in section
        else:
            # In a link's text Open WebUI reads `\\[y\\]` as math even when
            # each backslash is escaped.
            assert BACKSLASH_BRACKET.search(section) is None
        assert items(section) == [f"{title} — Setup (v2)"]


@pytest.mark.parametrize("title", ["Leave ] policy", "Leave [ policy", "a ] b [ c"])
def test_an_unpaired_bracket_in_a_link_is_a_character_reference(title: str) -> None:
    # A bare one would end or open the link; a backslash pair would be math.
    section = sources_section(
        [cited(title=title, heading_path=None, source_link=WIKI)], Language.ENGLISH
    )

    assert items(section) == [title]
    assert links(section) == [MARKDOWN.normalizeLink(WIKI)]
    assert math_closer(section) is None


@pytest.mark.parametrize(
    ("text", "closed"),
    [
        ("Answer\n```", "Answer\n```\n```"),
        ("Answer\n~~~~ python\ncode", "Answer\n~~~~ python\ncode\n~~~~"),
        ("````\n```", "````\n```\n````"),
        ("Answer\r\n```", "Answer\r\n```\n```"),
        ("```\ncode\n```", "```\ncode\n```"),
        ("Use ``` a`b to quote", "Use ``` a`b to quote"),
        ("``` a`b", "``` a`b"),
        ("    ```", "    ```"),
        ("Plain answer.", "Plain answer."),
    ],
)
def test_a_code_fence_the_answer_leaves_open_is_closed_first(
    text: str, closed: str
) -> None:
    reply = with_sources(text, [cited()], Language.ENGLISH)

    assert reply == closed + sources_section([cited()], Language.ENGLISH)
    assert links(reply) == [MARKDOWN.normalizeLink(f"{WIKI}#offset=0-120")]


def test_an_answer_without_citations_is_left_as_it_is() -> None:
    assert with_sources("Answer\n```", [], Language.ENGLISH) == "Answer\n```"


_ANY_TEXT = st.text(
    st.characters(codec="utf-8", exclude_categories=("Cs",)), max_size=60
)
# A title or heading as the native side sends it: cleaned for display.
_SHOWN_TEXT = _ANY_TEXT.map(display_text)
_LINKISH = st.one_of(
    _ANY_TEXT,
    _ANY_TEXT.map(WIKI.__add__),
    _ANY_TEXT.map("javascript:".__add__),
    st.sampled_from(["#offset=1-2", "#page=4", "`", "``x``", "x`", "<", ">", ")"]),
)


@settings(max_examples=500, deadline=None)
@given(
    title=_SHOWN_TEXT,
    heading_path=st.none() | _SHOWN_TEXT,
    source_link=st.none() | _LINKISH,
)
def test_only_a_checked_link_is_ever_clickable(
    title: str, heading_path: str | None, source_link: str | None
) -> None:
    section = sources_section(
        [cited(title=title, heading_path=heading_path, source_link=source_link)],
        Language.ENGLISH,
    )

    allowed = web_link(source_link)
    assert links(section) == (
        [] if allowed is None else [MARKDOWN.normalizeLink(allowed)]
    )
    kinds = {token.type for token in inline_tokens(section)}
    assert not kinds & {"image", "html_inline", "html_block"}
    # One list of one item: nothing inside it started a block of its own.
    blocks = [token.type for token in MARKDOWN.parse(section)]
    assert blocks.count("list_item_open") == 1
    assert blocks.count("ordered_list_open") == 1
    if heading_path is None and source_link is None and title.strip():
        assert items(section) == [" ".join(title.split())]
