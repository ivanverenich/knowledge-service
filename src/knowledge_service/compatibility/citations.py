"""An Answer's Citations, shown to an OpenAI client as a list of sources.

OpenAI's chat completion has no field for an Answer's sources that every
client shows, so the adapter writes them under the Answer's text, in
Markdown, which Open WebUI renders. The native `citation` events stay the
record of what was cited: this list is drawn from them alone, after the
server has confirmed each one for this reader, and adds nothing of its own.

What the rendering promises:

- **Only the native Citations.** One numbered line per Citation, in the
  native order; no list for an abstention or a failure.
- **A link only to a web page.** A source link becomes a clickable link
  only when it is an `http` or `https` address the ingestion policy would
  show unchanged, with at most the anchor's own fragment (`#offset=...` or
  `#page=...`). Any other location, such as a file path, is shown as code,
  so no renderer turns it into a link.
- **Text stays text.** Every ASCII punctuation mark in a title or heading
  is escaped, so neither can open a link, an image, HTML, or emphasis, or
  become an automatic link; the reader sees the title exactly. Closing
  parentheses and brackets are the marks left as they are: Open WebUI reads
  `\\(...\\)` and `\\[...\\]` as math before Markdown's escapes, and math needs
  its closing `\\)` or `\\]`. With every opening one escaped, neither closing
  mark can end a link. One `)` is escaped after all: right after the digits
  that start an unlinked line, where `1) Intro` would open a list inside
  the list and no `\\(` can come before it. Inside a link's text, where a
  bare `]` would end it,
  brackets that pair up stay as they are, and only an unpaired one is
  written as a character reference, such as `&#93;`, which Open WebUI shows
  as typed (M09-T08).
- **After the whole Answer.** A code fence the Answer leaves open is closed
  first, so the list is never shown as code.
- **In the reader's language.** The heading is "Sources" or "Джерела", by
  the rule that picks the language of the abstention message.
"""

import re
import string
from collections.abc import Sequence
from typing import Final

from knowledge_service.answering.citations import CitationPayload
from knowledge_service.ingestion.chunking import HEADING_SEPARATOR
from knowledge_service.ingestion.provenance import display_url
from knowledge_service.language import Language

_HEADINGS: Final = {Language.ENGLISH: "Sources", Language.UKRAINIAN: "Джерела"}
# The fragment an anchor adds after its location: where the Chunk starts.
_ANCHOR_FRAGMENT: Final = re.compile(r"#(?:offset=\d+-\d+|page=\d+)")
_PUNCTUATION: Final = frozenset(string.punctuation)
# Left unescaped: `\\)` or `\\]` would close math in Open WebUI.
_UNESCAPED: Final = frozenset(")]")
# An unpaired bracket inside a link's text: a bare one would end or open a
# link there, and a backslash pair would be math.
_REFERENCES: Final = {"[": "&#91;", "]": "&#93;"}
# A line that opens or closes a fenced code block: up to three spaces, then
# three or more backticks or tildes, then the rest of the line.
_FENCE: Final = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_LINE_END: Final = re.compile(r"\r\n|\r|\n")
# What opens an ordered list at the start of an item: up to nine ASCII
# digits and `)`, then a space or the end. (`1.` is safe: `.` is escaped.)
_LIST_MARKER: Final = re.compile(r"([0-9]{1,9})\)(?= |$)")
_BACKTICKS: Final = re.compile(r"`+")


def with_sources(
    text: str, citations: Sequence[CitationPayload], language: Language
) -> str:
    """The Answer's text, then its list of sources, if it has any."""
    if not citations:
        return text
    return closed_fences(text) + sources_section(citations, language)


def closed_fences(text: str) -> str:
    """`text`, with a code fence it leaves open closed on a line of its own."""
    fence: str | None = None
    for line in _LINE_END.split(text):
        matched = _FENCE.fullmatch(line)
        if matched is None:
            continue
        run, rest = matched.group(1), matched.group(2)
        if fence is None:
            # The info string of a backtick fence holds no backtick.
            if not (run[0] == "`" and "`" in rest):
                fence = run
        elif run[0] == fence[0] and len(run) >= len(fence) and not rest.strip(" \t"):
            fence = None
    return text if fence is None else f"{text}\n{fence}"


def sources_section(citations: Sequence[CitationPayload], language: Language) -> str:
    """The Markdown list of sources to add after the Answer, or "" for none."""
    if not citations:
        return ""
    heading = _HEADINGS.get(language, _HEADINGS[Language.ENGLISH])
    lines = [
        f"{number}. {_line(citation)}"
        for number, citation in enumerate(citations, start=1)
    ]
    return f"\n\n**{heading}**\n\n" + "\n".join(lines)


def web_link(source_link: str | None) -> str | None:
    """The link itself when a reader may open it, else None."""
    if source_link is None:
        return None
    location, mark, fragment = source_link.partition("#")
    if display_url(location) != location:
        return None
    if mark and not _ANCHOR_FRAGMENT.fullmatch(mark + fragment):
        return None
    return source_link


def _line(citation: CitationPayload) -> str:
    named = _label(citation.title, citation.heading_path)
    link = web_link(citation.source_link)
    if link is not None:
        text = _plain(named or link, link_text=True)
        # An angle-bracket destination may hold parentheses; `display_url`
        # already refused `<`, `>`, spaces, and line breaks.
        destination = f"(<{link}>)"
        return f"[{text}]{destination}"
    label = _not_a_list_marker(_plain(named))
    location = _single_line(citation.source_link or "")
    if not location:
        return label
    code = _code(location)
    return f"{label} ({code})" if label else code


def _label(title: str, heading_path: str | None) -> str:
    """The title and the headings, without the title twice.

    A heading path often starts with the Document's own first heading,
    which is usually its title: then the path alone names the place.
    """
    title = _single_line(title)
    heading = _single_line(heading_path or "")
    if not heading:
        return title
    if not title or heading == title or heading.startswith(title + HEADING_SEPARATOR):
        return heading
    return f"{title} — {heading}"


def _single_line(value: str) -> str:
    return " ".join(value.split())


def _plain(value: str, *, link_text: bool = False) -> str:
    """`value` on one line, with every ASCII punctuation mark escaped
    except a closing parenthesis or bracket; in a link's text, brackets
    that pair up are kept and unpaired ones become character references."""
    text = _single_line(value)
    paired = _paired_brackets(text) if link_text else frozenset[int]()
    return "".join(
        character
        if index in paired
        else _REFERENCES[character]
        if link_text and character in _REFERENCES
        else f"\\{character}"
        if character in _PUNCTUATION and character not in _UNESCAPED
        else character
        for index, character in enumerate(text)
    )


def _not_a_list_marker(label: str) -> str:
    """`label` with the `)` of a leading `1)` escaped, so it opens no list.

    Open WebUI closes math with `\\)` only after a `\\(` earlier in the same
    item, and only digits come before this one, so here it is plain text.
    """
    marker = _LIST_MARKER.match(label)
    if marker is None:
        return label
    return f"{marker.group(1)}\\){label[marker.end() :]}"


def _paired_brackets(text: str) -> frozenset[int]:
    """The positions of square brackets that close what they open.

    A bracket right after a backslash never counts: in a link's text, Open
    WebUI reads `\\[y\\]` as math even when each backslash is escaped.
    """
    opened: list[int] = []
    paired: set[int] = set()
    for index, character in enumerate(text):
        if index and text[index - 1] == "\\":
            continue
        if character == "[":
            opened.append(index)
        elif character == "]" and opened:
            paired.update((opened.pop(), index))
    return frozenset(paired)


def _code(value: str) -> str:
    """`value` as a code span: a fence of backticks longer than any inside."""
    runs = {len(run) for run in _BACKTICKS.findall(value)}
    width = 1
    while width in runs:
        width += 1
    fence = "`" * width
    # One space on each side is dropped by the renderer; it lets the value
    # start or end with a backtick.
    return f"{fence} {value} {fence}"
