"""Passages: the Chunks a generated Evaluation Case may name as its evidence.

A case names a Chunk by its Document's corpus path and its heading path
(`EvidenceReference`). This module cuts each corpus Document the way
ingestion does (`parse_markdown`, then `chunk_by_structure` with the default
budgets) and keeps only the Chunks such a reference finds exactly once:

- a Chunk with no heading above it is left out, because a reference needs a
  heading;
- a heading path shared by two Chunks of one Document is left out, because
  the reference would be ambiguous.

The language and the reader group come from the corpus, not from detection:
a Kubernetes page under `uk/` is Ukrainian even when its English terms make
detection say `mixed`.

Nothing here calls a model, reads a database, or logs text.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from knowledge_service.evaluation_datasets import (
    EvidenceReference,
    InvalidEvaluationDataset,
)
from knowledge_service.identity.context import plain_group_path
from knowledge_service.ingestion.chunking import chunk_by_structure
from knowledge_service.ingestion.parsers.markdown_parser import (
    MAX_CHARACTERS,
    parse_markdown,
)
from knowledge_service.ingestion.parsers.structure import BlockKind
from knowledge_service.language import Language

MAX_IDENTIFIERS = 20
MAX_IDENTIFIER_CHARACTERS = 64
_GROUP = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# The most the Markdown parser reads; a longer Document is refused here.
MAX_DOCUMENT_CHARACTERS = MAX_CHARACTERS
# Hugo shortcodes such as {{< glossary_tooltip term_id="pod" >}}: markup.
_SHORTCODE = re.compile(r"\{\{[<%].*?[%>]\}\}", re.DOTALL)
# A word holding one of these is markup or an attribute, not an identifier.
_MARKUP = frozenset('="<>{}')
# The Ukrainian apostrophe (U+02BC) counts as a letter in Unicode.
_APOSTROPHE = 0x02BC
# Punctuation that wraps a word in prose and is not part of it.
_WRAPPING = "`'\"()[]{}<>,;:!?.«»“”„*"


class InvalidCorpusText(ValueError):
    """A corpus Document handed to `passages` breaks a rule."""


@dataclass(frozen=True, slots=True)
class CorpusText:
    """One corpus Document: its path, language, reader group, and Markdown text.

    `group` is a group name such as `payments`, or None when everyone may
    read the Document.
    """

    document: str
    language: Language
    group: str | None
    text: str = field(repr=False)

    def __post_init__(self) -> None:
        try:
            EvidenceReference(self.document, "check")
        except InvalidEvaluationDataset:
            raise InvalidCorpusText(
                "a document must be a lowercase corpus path"
            ) from None
        if self.language not in (Language.ENGLISH, Language.UKRAINIAN):
            raise InvalidCorpusText(f"{self.document}: the language must be en or uk")
        if self.group is not None and (
            type(self.group) is not str
            or _GROUP.fullmatch(self.group) is None
            # The reader's group path a plan builds from it must be valid too.
            or not plain_group_path(f"/{self.group}")
        ):
            raise InvalidCorpusText(f"{self.document}: the group is not a group name")
        if type(self.text) is not str or len(self.text) > MAX_DOCUMENT_CHARACTERS:
            raise InvalidCorpusText(
                f"{self.document}: the text must be at most"
                f" {MAX_DOCUMENT_CHARACTERS} characters"
            )
        try:
            # A lone surrogate cannot be sent to a model or written to a file.
            self.text.encode("utf-8")
        except UnicodeEncodeError:
            raise InvalidCorpusText(f"{self.document}: the text is not UTF-8") from None


@dataclass(frozen=True, slots=True)
class Passage:
    """One Chunk a reference finds exactly once, with what a plan needs to know."""

    document: str
    heading: str = field(repr=False)
    language: Language
    group: str | None
    text: str = field(repr=False)
    has_table: bool
    # Words such as DATABASE_HOST or v1.29 that must be typed exactly.
    identifiers: tuple[str, ...] = field(repr=False)

    @property
    def reference(self) -> EvidenceReference:
        return EvidenceReference(self.document, self.heading)


def passages(texts: Iterable[CorpusText]) -> tuple[Passage, ...]:
    """Every Passage of every Document, in Document and reading order.

    Raises `InvalidCorpusText` when two Documents share a corpus path.
    """
    found: list[Passage] = []
    seen: set[str] = set()
    for corpus_text in texts:
        if type(corpus_text) is not CorpusText:
            raise InvalidCorpusText("every Document must be a CorpusText")
        if corpus_text.document in seen:
            raise InvalidCorpusText(f"{corpus_text.document} appears twice")
        seen.add(corpus_text.document)
        found.extend(_document_passages(corpus_text))
    return tuple(found)


def _document_passages(corpus_text: CorpusText) -> list[Passage]:
    parsed = parse_markdown(corpus_text.text)
    chunks = chunk_by_structure(parsed)
    headings = Counter(chunk.heading_path for chunk in chunks)
    kept: list[Passage] = []
    for chunk in chunks:
        heading = chunk.heading_path
        if heading is None or headings[heading] != 1:
            continue
        try:
            EvidenceReference(corpus_text.document, heading)
        except InvalidEvaluationDataset:
            # A heading a reference cannot spell, such as one not in NFC.
            continue
        blocks = parsed.blocks[chunk.first_block : chunk.last_block + 1]
        kept.append(
            Passage(
                document=corpus_text.document,
                heading=heading,
                language=corpus_text.language,
                group=corpus_text.group,
                text=chunk.text,
                has_table=any(block.kind is BlockKind.TABLE for block in blocks),
                identifiers=identifiers(chunk.text),
            )
        )
    return kept


def without_front_matter(text: str) -> str:
    """The text after a leading YAML front matter block, or the text unchanged.

    Hugo pages open with `---`, settings, and `---`. Markdown reads that
    closing line as a heading underline, so the settings would become a
    heading such as "title: Pods content_type: concept". A block that never
    closes is left alone.
    """
    if not text.startswith("---\n"):
        return text
    end = text.find("\n---\n", 3)
    return text if end < 0 else text[end + len("\n---\n") :]


def _mixed(word: str) -> bool:
    """Whether Latin and Cyrillic letters touch inside one run of letters.

    That is a field name typed with two keyboard layouts, such as a Latin c
    inside a Cyrillic word. A hyphen or the Ukrainian apostrophe between
    them, as in "init-" plus a Ukrainian ending, is ordinary Ukrainian.
    """
    latin = cyrillic = False
    for char in word:
        if not char.isalpha() or ord(char) == _APOSTROPHE:
            latin = cyrillic = False
            continue
        latin = latin or char.isascii()
        cyrillic = cyrillic or 0x0400 <= ord(char) <= 0x04FF
        if latin and cyrillic:
            return True
    return False


def identifiers(text: str) -> tuple[str, ...]:
    """The words of `text` a person must type exactly, sorted, at most 20.

    A word counts when it holds an underscore, both a letter and a digit, or
    both Latin and Cyrillic letters (a field name typed with mixed keyboard
    layouts). Hugo shortcodes and words holding markup characters are
    skipped. Each one appears in `text` exactly as returned.
    """
    words: set[str] = set()
    for raw in _SHORTCODE.sub(" ", text).split():
        word = raw.strip(_WRAPPING)
        if (
            not 3 <= len(word) <= MAX_IDENTIFIER_CHARACTERS
            or _MARKUP.intersection(word)
            or word not in text
        ):
            continue
        letters = any(char.isalpha() for char in word)
        has_digit = any(char.isdigit() for char in word)
        if ("_" in word and letters) or (letters and has_digit) or _mixed(word):
            words.add(word)
    return tuple(sorted(words))[:MAX_IDENTIFIERS]
