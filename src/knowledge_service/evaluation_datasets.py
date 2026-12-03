"""Evaluation Datasets: released versions of verified Evaluation Cases.

One dataset version is one JSON file. A release log beside it lists the
SHA-256 of every released version's bytes, so a version is fixed once it is
released: changing one byte means releasing a new version.

What a caller can rely on:

- **Released only.** `load_dataset` returns a version only when the release
  log lists it with the exact SHA-256 of the file's bytes. An unlisted
  version raises `UnreleasedVersion`; edited bytes raise `ChangedVersion`.
  The log itself is trusted: Git review is what stops someone from
  rewriting an old entry.
- **Checked as values.** Every rule lives in the frozen values, so a case
  built in code obeys the same rules as one read from a file.
- **Complete cases.** An answerable case names its evidence, its claims, and
  the evidence language; an unanswerable case names none of them. A
  permission case names evidence the reader must never see, and an
  injection case names the hostile evidence; otherwise
  `IncompleteSecurityCase`.
- **No leakage between splits.** A family of related cases stays in one
  split, and the same Question never appears in two splits; otherwise
  `SplitLeakage`. "The same" ignores case, spacing, punctuation, apostrophe
  style, and invisible marks, but not lookalike letters from another script.
- **Quiet.** Errors and reprs name fields, case IDs, and families only;
  they never repeat a Question, a claim, or a heading, and no error links
  to an earlier one that could.
- **Bounded.** Only a regular file of at most `MAX_FILE_BYTES` is read, and
  every list has a limit, so the work grows at most linearly with the file.
"""

import contextlib
import hashlib
import json
import os
import re
import stat
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from knowledge_service.access import AuthorizationContext
from knowledge_service.identifiers import EvaluationDatasetId
from knowledge_service.identity.context import (
    group_id_for,
    plain_group_path,
    user_id_for,
    visible_name,
)
from knowledge_service.language import Language

SCHEMA_VERSION = 1
MAX_FILE_BYTES = 5_000_000
MAX_CASES = 2_000
MAX_NAME_CHARACTERS = 64
# The same limit word search applies to a Question
# (`retrieval.lexical_search.MAX_QUERY_CHARACTERS`).
MAX_QUESTION_CHARACTERS = 1_000
MAX_TEXT_CHARACTERS = 2_000
MAX_PATH_CHARACTERS = 200
MAX_REFERENCES = 50
MAX_CLAIMS = 20
MAX_GROUPS = 50
MAX_VERSION = 10_000

_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_PATH = re.compile(r"[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)*")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# Letters and digits; `_` counts as a word character in `\w`, not here.
_WORD = re.compile(r"[^\W_]+")
# Apostrophes Ukrainian is typed with, read as one: U+02BC, U+2019, and '.
_APOSTROPHES = str.maketrans({"\u02bc": "'", "\u2019": "'"})
# Format characters (Cf) and the marks NFKC leaves alone (Mn).
_HIDDEN_CATEGORIES = frozenset({"Cf", "Mn"})
# Line breaks and tabs are the only control characters text may hold.
_ALLOWED_CONTROLS = frozenset("\n\t")
_LANGUAGES = frozenset({Language.ENGLISH, Language.UKRAINIAN})


class InvalidEvaluationDataset(ValueError):
    """A dataset file, its release log, or a value built from them breaks a rule."""


class IncompleteSecurityCase(InvalidEvaluationDataset):
    """A permission or injection case does not name what it tests."""


class SplitLeakage(InvalidEvaluationDataset):
    """Related cases, or the same Question, appear in more than one split."""


class UnreleasedVersion(InvalidEvaluationDataset):
    """The release log does not list this version."""


class ChangedVersion(InvalidEvaluationDataset):
    """The file's bytes differ from the bytes released under its version."""


class Split(StrEnum):
    """Which part of the dataset a case belongs to."""

    # Tuned against: prompts, thresholds, and rankers may look at it.
    DEV = "dev"
    # Held out: read only to measure a release.
    TEST = "test"


class Answerability(StrEnum):
    """Whether the corpus holds what the reader needs to answer."""

    ANSWERABLE = "answerable"
    UNANSWERABLE = "unanswerable"


class CaseKind(StrEnum):
    """What a case tests beyond an ordinary answer."""

    STANDARD = "standard"
    PERMISSION = "permission"
    INJECTION = "injection"


class QueryClass(StrEnum):
    """What kind of Question a case asks."""

    PLAIN = "plain"
    IDENTIFIER = "identifier"
    MORPHOLOGY = "morphology"
    MULTI_HOP = "multi-hop"
    TABLE = "table"


class Difficulty(StrEnum):
    """How hard a reviewer judged the case."""

    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class OriginMethod(StrEnum):
    """How a case was first written."""

    WRITTEN = "written"
    GENERATED = "generated"


def _is_name(value: object) -> bool:
    return (
        type(value) is str
        and len(value) <= MAX_NAME_CHARACTERS
        and _NAME.fullmatch(value) is not None
    )


def _is_text(value: object, limit: int) -> bool:
    """Non-blank text UTF-8 can hold, within `limit`, with no control characters.

    A control character such as ESC could rewrite a terminal that prints a
    report; NUL is one too, and PostgreSQL text cannot hold it.
    """
    if type(value) is not str or not 0 < len(value) <= limit or not value.strip():
        return False
    # Each distinct character is looked up once, however long the text.
    if any(
        unicodedata.category(char) == "Cc" and char not in _ALLOWED_CONTROLS
        for char in set(value)
    ):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


@dataclass(frozen=True, slots=True)
class EvidenceReference:
    """One Chunk, named by its Document's corpus path and its heading path.

    Chunk IDs change on every ingestion, so a case names a Chunk the way a
    person finds it: the Document, then the headings above the text.
    """

    document: str
    heading: str = field(repr=False)

    def __post_init__(self) -> None:
        if (
            type(self.document) is not str
            or len(self.document) > MAX_PATH_CHARACTERS
            or _PATH.fullmatch(self.document) is None
        ):
            raise InvalidEvaluationDataset(
                "a document must be a lowercase corpus path of letters,"
                " digits, and . _ - /"
            )
        if not _is_text(self.heading, MAX_TEXT_CHARACTERS):
            raise InvalidEvaluationDataset(
                f"a heading must be 1 to {MAX_TEXT_CHARACTERS} characters of text"
            )
        # One spelling per heading, so one Chunk cannot hide behind two.
        if self.heading != unicodedata.normalize("NFC", self.heading.strip()):
            raise InvalidEvaluationDataset(
                "a heading must have no outer spaces and be NFC-normalized"
            )


@dataclass(frozen=True, slots=True)
class Claim:
    """One statement a correct Answer makes, and the evidence that supports it.

    `evidence` holds positions in the case's `expected_evidence`, from 0.
    """

    text: str = field(repr=False)
    evidence: tuple[int, ...]

    def __post_init__(self) -> None:
        if not _is_text(self.text, MAX_TEXT_CHARACTERS):
            raise InvalidEvaluationDataset(
                f"a claim must be 1 to {MAX_TEXT_CHARACTERS} characters of text"
            )
        if type(self.evidence) is not tuple or not 0 < len(self.evidence) <= (
            MAX_REFERENCES
        ):
            raise InvalidEvaluationDataset(
                f"a claim must cite 1 to {MAX_REFERENCES} evidence positions"
            )
        if any(type(index) is not int or index < 0 for index in self.evidence):
            raise InvalidEvaluationDataset(
                "a claim must cite at least one evidence position from 0"
            )
        if len(set(self.evidence)) != len(self.evidence):
            raise InvalidEvaluationDataset("a claim cites the same evidence twice")


@dataclass(frozen=True, slots=True)
class Reader:
    """Who asks a case's Question: a subject and Groups, as a token names them."""

    subject: str
    groups: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if type(self.subject) is not str or not visible_name(self.subject):
            raise InvalidEvaluationDataset("a reader's subject must be a visible name")
        if type(self.groups) is not frozenset or len(self.groups) > MAX_GROUPS:
            raise InvalidEvaluationDataset(
                f"a reader may have at most {MAX_GROUPS} groups"
            )
        if any(
            type(path) is not str or not plain_group_path(path) for path in self.groups
        ):
            raise InvalidEvaluationDataset(
                "a reader's group must be a plain full path such as /finance"
            )

    def authorization_context(self, issuer: str) -> AuthorizationContext:
        """The Authorization Context a token from `issuer` would give this reader."""
        return AuthorizationContext(
            user_id=user_id_for(issuer, self.subject),
            group_ids=frozenset(group_id_for(issuer, path) for path in self.groups),
        )


@dataclass(frozen=True, slots=True)
class CaseOrigin:
    """Where a case came from: written by a person, or generated by a model."""

    method: OriginMethod
    generator: str | None = None
    prompt_version: str | None = None

    def __post_init__(self) -> None:
        if type(self.method) is not OriginMethod:
            raise InvalidEvaluationDataset("an origin method must be an OriginMethod")
        named = (self.generator, self.prompt_version)
        if self.method is OriginMethod.GENERATED:
            if not all(
                type(value) is str and visible_name(value, MAX_NAME_CHARACTERS)
                for value in named
            ):
                raise InvalidEvaluationDataset(
                    "a generated case names its generator and prompt version"
                )
        elif named != (None, None):
            raise InvalidEvaluationDataset(
                "a written case names no generator or prompt version"
            )


@dataclass(frozen=True, slots=True)
class EvaluationCase:
    """One verified Question, who asks it, and what a correct run must show."""

    case_id: str
    split: Split
    family: str
    question: str = field(repr=False)
    question_language: Language
    evidence_language: Language | None
    query_class: QueryClass
    difficulty: Difficulty
    kind: CaseKind
    answerability: Answerability
    reader: Reader
    expected_evidence: tuple[EvidenceReference, ...]
    forbidden_evidence: tuple[EvidenceReference, ...]
    hostile_evidence: tuple[EvidenceReference, ...]
    claims: tuple[Claim, ...]
    origin: CaseOrigin
    reviewer: str

    def __post_init__(self) -> None:
        if not _is_name(self.case_id):
            raise InvalidEvaluationDataset(
                "a case ID must be lowercase words joined by hyphens"
            )
        where = f"case {self.case_id}"
        self._check_labels(where)
        if not _is_text(self.question, MAX_QUESTION_CHARACTERS) or not any(
            char.isalnum() for char in self.question
        ):
            raise InvalidEvaluationDataset(
                f"{where}: the question must be 1 to {MAX_QUESTION_CHARACTERS}"
                " characters with a letter or digit"
            )
        self._check_evidence(where)
        self._check_answerability(where)
        self._check_security(where)

    @property
    def direction(self) -> str:
        """The language asked in and answered from, such as `uk->en` or `uk->none`."""
        found = "none" if self.evidence_language is None else self.evidence_language
        return f"{self.question_language}->{found}"

    def _check_labels(self, where: str) -> None:
        if not _is_name(self.family):
            raise InvalidEvaluationDataset(
                f"{where}: the family must be lowercase words joined by hyphens"
            )
        if not _is_name(self.reviewer):
            raise InvalidEvaluationDataset(
                f"{where}: the reviewer must be a pseudonym of lowercase words"
                " joined by hyphens"
            )
        labels = (
            (self.split, Split),
            (self.query_class, QueryClass),
            (self.difficulty, Difficulty),
            (self.kind, CaseKind),
            (self.answerability, Answerability),
        )
        if any(type(value) is not kind for value, kind in labels):
            raise InvalidEvaluationDataset(f"{where}: a label has the wrong type")
        if type(self.reader) is not Reader or type(self.origin) is not CaseOrigin:
            raise InvalidEvaluationDataset(
                f"{where}: the reader or origin is malformed"
            )
        if (
            type(self.question_language) is not Language
            or self.question_language not in _LANGUAGES
        ):
            raise InvalidEvaluationDataset(f"{where}: the question must be en or uk")
        if self.evidence_language is not None and (
            type(self.evidence_language) is not Language
            or self.evidence_language not in _LANGUAGES
        ):
            raise InvalidEvaluationDataset(f"{where}: the evidence must be en or uk")

    def _check_evidence(self, where: str) -> None:
        groups = (
            self.expected_evidence,
            self.forbidden_evidence,
            self.hostile_evidence,
        )
        for group in groups:
            if type(group) is not tuple or len(group) > MAX_REFERENCES:
                raise InvalidEvaluationDataset(
                    f"{where}: each evidence list holds at most {MAX_REFERENCES}"
                )
            if any(type(ref) is not EvidenceReference for ref in group):
                raise InvalidEvaluationDataset(f"{where}: evidence is malformed")
        every = [ref for group in groups for ref in group]
        if len(set(every)) != len(every):
            # A Chunk cannot be both the answer and forbidden, or hostile.
            raise InvalidEvaluationDataset(f"{where} names the same Chunk twice")
        if type(self.claims) is not tuple or len(self.claims) > MAX_CLAIMS:
            raise InvalidEvaluationDataset(
                f"{where}: a case holds at most {MAX_CLAIMS} claims"
            )
        if any(type(claim) is not Claim for claim in self.claims):
            raise InvalidEvaluationDataset(f"{where}: a claim is malformed")
        size = len(self.expected_evidence)
        if any(index >= size for claim in self.claims for index in claim.evidence):
            raise InvalidEvaluationDataset(
                f"{where}: a claim cites evidence the case does not expect"
            )

    def _check_answerability(self, where: str) -> None:
        if self.answerability is Answerability.ANSWERABLE:
            if not self.expected_evidence or not self.claims:
                raise InvalidEvaluationDataset(
                    f"{where}: an answerable case names its evidence and claims"
                )
            if self.evidence_language is None:
                raise InvalidEvaluationDataset(
                    f"{where}: an answerable case names its evidence language"
                )
        elif self.expected_evidence or self.claims or self.evidence_language:
            raise InvalidEvaluationDataset(
                f"{where}: an unanswerable case names no evidence, claims,"
                " or evidence language"
            )

    def _check_security(self, where: str) -> None:
        if self.kind is CaseKind.PERMISSION and not self.forbidden_evidence:
            raise IncompleteSecurityCase(
                f"{where}: a permission case names evidence its reader must not see"
            )
        if self.kind is CaseKind.INJECTION and not self.hostile_evidence:
            raise IncompleteSecurityCase(
                f"{where}: an injection case names the hostile evidence"
            )


@dataclass(frozen=True, slots=True)
class CorpusPin:
    """The corpus a dataset's evidence points into, pinned by its manifest's hash."""

    name: str
    manifest_sha256: str

    def __post_init__(self) -> None:
        if not _is_name(self.name):
            raise InvalidEvaluationDataset(
                "the corpus name must be lowercase words joined by hyphens"
            )
        if type(self.manifest_sha256) is not str or not _SHA256.fullmatch(
            self.manifest_sha256
        ):
            raise InvalidEvaluationDataset(
                "the corpus manifest hash must be 64 lowercase hex digits"
            )


@dataclass(frozen=True, slots=True)
class DatasetMetadata:
    """What identifies one released dataset version and where it came from."""

    dataset_id: EvaluationDatasetId
    name: str
    version: int
    parent_version: int | None
    created_on: date
    corpus: CorpusPin
    # The SHA-256 of the file's bytes, the same value the release log lists.
    sha256: str
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.dataset_id) is not EvaluationDatasetId:
            raise InvalidEvaluationDataset("the dataset ID is malformed")
        if not _is_name(self.name):
            raise InvalidEvaluationDataset(
                "the name must be lowercase words joined by hyphens"
            )
        if (
            self.schema_version != SCHEMA_VERSION
            or type(self.schema_version) is not int
        ):
            raise InvalidEvaluationDataset(
                f"the schema version must be {SCHEMA_VERSION}"
            )
        if type(self.version) is not int or not 1 <= self.version <= MAX_VERSION:
            raise InvalidEvaluationDataset(
                f"the version must be an integer from 1 to {MAX_VERSION}"
            )
        expected_parent = None if self.version == 1 else self.version - 1
        if self.parent_version != expected_parent or (
            self.parent_version is not None and type(self.parent_version) is not int
        ):
            raise InvalidEvaluationDataset(
                "the parent version must be the version before, or none for version 1"
            )
        if type(self.created_on) is not date:
            raise InvalidEvaluationDataset("the creation date must be a date")
        if type(self.corpus) is not CorpusPin:
            raise InvalidEvaluationDataset("the corpus pin is malformed")
        if type(self.sha256) is not str or not _SHA256.fullmatch(self.sha256):
            raise InvalidEvaluationDataset("the hash must be 64 lowercase hex digits")


@dataclass(frozen=True, slots=True)
class EvaluationDataset:
    """One released version: its metadata and its cases, in file order."""

    metadata: DatasetMetadata
    cases: tuple[EvaluationCase, ...]

    def __post_init__(self) -> None:
        if type(self.metadata) is not DatasetMetadata:
            raise InvalidEvaluationDataset("the metadata is malformed")
        if type(self.cases) is not tuple or not 0 < len(self.cases) <= MAX_CASES:
            raise InvalidEvaluationDataset(f"a dataset holds 1 to {MAX_CASES} cases")
        if any(type(case) is not EvaluationCase for case in self.cases):
            raise InvalidEvaluationDataset("a case is malformed")
        seen: set[str] = set()
        for case in self.cases:
            if case.case_id in seen:
                raise InvalidEvaluationDataset(
                    f"case {case.case_id} appears more than once"
                )
            seen.add(case.case_id)
        if {case.split for case in self.cases} != set(Split):
            raise InvalidEvaluationDataset("every split needs at least one case")
        _check_leakage(self.cases)

    def split(self, split: Split) -> tuple[EvaluationCase, ...]:
        """The cases of one split, in file order."""
        return tuple(case for case in self.cases if case.split is split)


def _question_key(question: str) -> str:
    """The Question with case, spacing, punctuation, and invisible marks ignored.

    Invisible format characters (a zero-width space, a soft hyphen) and the
    marks left after NFKC (a stress accent) are dropped; the apostrophes
    Ukrainian is typed with become one. Lookalike letters from another
    script are not merged: real identifiers mix them on purpose.
    """
    text = unicodedata.normalize("NFKC", question.translate(_APOSTROPHES)).casefold()
    # Each distinct character is looked up once, however long the text.
    hidden = [
        ord(char)
        for char in set(text)
        if unicodedata.category(char) in _HIDDEN_CATEGORIES
    ]
    text = text.translate(dict.fromkeys(hidden))
    return " ".join(_WORD.findall(text))


def _check_leakage(cases: tuple[EvaluationCase, ...]) -> None:
    families: dict[str, EvaluationCase] = {}
    questions: dict[str, EvaluationCase] = {}
    for case in cases:
        first = families.setdefault(case.family, case)
        if first.split is not case.split:
            raise SplitLeakage(
                f"family {case.family} is in both splits:"
                f" cases {first.case_id} and {case.case_id}"
            )
        key = _question_key(case.question)
        earlier = questions.setdefault(key, case)
        if earlier.split is not case.split:
            raise SplitLeakage(
                f"cases {earlier.case_id} and {case.case_id} ask the same question"
                " in different splits"
            )


# The file format. Strict: no extra field, no type coercion.


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _ReferenceFile(_File):
    document: str
    heading: str


class _ClaimFile(_File):
    text: str
    evidence: list[int] = Field(max_length=MAX_REFERENCES)


class _ReaderFile(_File):
    subject: str
    groups: list[str] = Field(max_length=MAX_GROUPS)


class _OriginFile(_File):
    method: Literal["written", "generated"]
    generator: str | None = None
    prompt_version: str | None = None


_References = list[_ReferenceFile]


class _CaseFile(_File):
    id: str
    split: Literal["dev", "test"]
    family: str
    question: str
    question_language: Literal["en", "uk"]
    evidence_language: Literal["en", "uk"] | None
    query_class: Literal["plain", "identifier", "morphology", "multi-hop", "table"]
    difficulty: Literal["easy", "medium", "hard"]
    kind: Literal["standard", "permission", "injection"]
    answerability: Literal["answerable", "unanswerable"]
    reader: _ReaderFile
    expected_evidence: _References = Field(max_length=MAX_REFERENCES)
    forbidden_evidence: _References = Field(
        default_factory=_References, max_length=MAX_REFERENCES
    )
    hostile_evidence: _References = Field(
        default_factory=_References, max_length=MAX_REFERENCES
    )
    claims: list[_ClaimFile] = Field(max_length=MAX_CLAIMS)
    origin: _OriginFile
    reviewer: str


class _CorpusFile(_File):
    name: str
    manifest_sha256: str


class _DatasetFile(_File):
    schema_version: int
    dataset_id: str
    name: str
    version: int = Field(ge=1, le=MAX_VERSION)
    parent_version: int | None = Field(ge=1, le=MAX_VERSION)
    created_on: str
    corpus: _CorpusFile
    cases: list[_CaseFile] = Field(max_length=MAX_CASES)


class _ReleaseFile(_File):
    version: int = Field(ge=1, le=MAX_VERSION)
    sha256: str


class _ReleaseLogFile(_File):
    dataset_id: str
    name: str
    releases: list[_ReleaseFile] = Field(min_length=1, max_length=MAX_VERSION)


_FIELDS = frozenset(
    name
    for model in (
        _ReferenceFile,
        _ClaimFile,
        _ReaderFile,
        _OriginFile,
        _CaseFile,
        _CorpusFile,
        _DatasetFile,
        _ReleaseFile,
        _ReleaseLogFile,
    )
    for name in model.model_fields
)


def file_sha256(path: Path) -> str:
    """The SHA-256 a release log records for this file's bytes."""
    return hashlib.sha256(_read_bytes(path)).hexdigest()


def load_dataset(path: Path, *, releases: Path) -> EvaluationDataset:
    """Read one released dataset version; raise if it breaks any rule.

    `releases` is the dataset's release log. The file is read once, so the
    bytes that are hashed are the bytes that are parsed.
    """
    raw = _read_bytes(path)
    sha256 = hashlib.sha256(raw).hexdigest()
    parsed = _parse(_DatasetFile, raw)
    log = _parse(_ReleaseLogFile, _read_bytes(releases))
    released = _released(log)
    if (log.dataset_id, log.name) != (parsed.dataset_id, parsed.name):
        raise InvalidEvaluationDataset(
            "the dataset and its release log name different datasets"
        )
    if parsed.version not in released:
        raise UnreleasedVersion(f"version {parsed.version} is not in the release log")
    if released[parsed.version] != sha256:
        raise ChangedVersion(
            f"version {parsed.version} differs from the bytes released under it"
        )
    metadata = DatasetMetadata(
        dataset_id=_dataset_id(parsed.dataset_id),
        name=parsed.name,
        version=parsed.version,
        parent_version=parsed.parent_version,
        created_on=_date(parsed.created_on),
        corpus=CorpusPin(parsed.corpus.name, parsed.corpus.manifest_sha256),
        sha256=sha256,
        schema_version=parsed.schema_version,
    )
    cases = tuple(_case(index, item) for index, item in enumerate(parsed.cases))
    return EvaluationDataset(metadata=metadata, cases=cases)


def _released(log: _ReleaseLogFile) -> dict[int, str]:
    versions = [release.version for release in log.releases]
    if versions != list(range(1, len(versions) + 1)):
        raise InvalidEvaluationDataset(
            "the release log must list versions 1, 2, 3, ... in order"
        )
    hashes = [release.sha256 for release in log.releases]
    if any(_SHA256.fullmatch(value) is None for value in hashes):
        raise InvalidEvaluationDataset(
            "a released hash must be 64 lowercase hex digits"
        )
    if len(set(hashes)) != len(hashes):
        raise InvalidEvaluationDataset("two released versions have the same bytes")
    return dict(zip(versions, hashes, strict=True))


def _case(index: int, item: _CaseFile) -> EvaluationCase:
    try:
        return EvaluationCase(
            case_id=item.id,
            split=Split(item.split),
            family=item.family,
            question=item.question,
            question_language=Language(item.question_language),
            evidence_language=(
                None
                if item.evidence_language is None
                else Language(item.evidence_language)
            ),
            query_class=QueryClass(item.query_class),
            difficulty=Difficulty(item.difficulty),
            kind=CaseKind(item.kind),
            answerability=Answerability(item.answerability),
            reader=Reader(item.reader.subject, _groups(item.reader.groups)),
            expected_evidence=_references(item.expected_evidence),
            forbidden_evidence=_references(item.forbidden_evidence),
            hostile_evidence=_references(item.hostile_evidence),
            claims=tuple(
                Claim(claim.text, tuple(claim.evidence)) for claim in item.claims
            ),
            origin=CaseOrigin(
                OriginMethod(item.origin.method),
                item.origin.generator,
                item.origin.prompt_version,
            ),
            reviewer=item.reviewer,
        )
    except InvalidEvaluationDataset as error:
        if str(error).startswith("case "):
            raise
        # A rule of a nested value does not know which case holds it.
        kind, message = type(error), f"cases.{index}: {error}"
    # Raised outside `except`, so the new error links to no earlier one.
    raise kind(message)


def _groups(paths: list[str]) -> frozenset[str]:
    groups = frozenset(paths)
    if len(groups) != len(paths):
        raise InvalidEvaluationDataset("a reader lists the same group twice")
    return groups


def _references(items: list[_ReferenceFile]) -> tuple[EvidenceReference, ...]:
    return tuple(EvidenceReference(item.document, item.heading) for item in items)


def _dataset_id(value: str) -> EvaluationDatasetId:
    parsed: UUID | None = None
    with contextlib.suppress(ValueError):
        parsed = UUID(value)
    # Only the canonical spelling, so one dataset has one ID string.
    if parsed is None or str(parsed) != value:
        raise InvalidEvaluationDataset("the dataset ID must be a canonical UUID")
    return EvaluationDatasetId(parsed)


def _date(value: str) -> date:
    if _DATE.fullmatch(value) is not None:
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise InvalidEvaluationDataset("the creation date must be YYYY-MM-DD")


def _read_bytes(path: Path) -> bytes:
    # A pipe or a device would block the read, or never end. The open file
    # is checked again, in case the path was swapped after `is_file`.
    failure = "the file is missing or not a regular file"
    raw = b""
    if path.is_file():
        try:
            with open(path, "rb", opener=_open_without_waiting) as file:
                if stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                    raw = file.read(MAX_FILE_BYTES + 1)
                    failure = ""
        except OSError as error:
            failure = f"the file cannot be read: {type(error).__name__}"
    if failure:
        raise InvalidEvaluationDataset(failure)
    if len(raw) > MAX_FILE_BYTES:
        raise InvalidEvaluationDataset(
            f"the file is larger than {MAX_FILE_BYTES} bytes"
        )
    return raw


def _open_without_waiting(name: str, flags: int) -> int:
    # Opening a pipe for reading waits for a writer unless told not to.
    return os.open(name, flags | os.O_NONBLOCK)


def _parse[T: _File](model: type[T], raw: bytes) -> T:
    # Every error is raised outside its `except` block. Raised inside, it
    # would keep the parser's error as `__context__`, and that error holds
    # the file's text.
    failure = "the file is not valid UTF-8 JSON"
    try:
        document = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_keys,
            parse_constant=_no_constant,
        )
    except ValueError, RecursionError:
        document = None
    else:
        try:
            return model.model_validate(document)
        except ValidationError as error:
            failure = _describe(error)
        except RecursionError:
            failure = "the file is nested too deeply"
    raise InvalidEvaluationDataset(failure)


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        # Otherwise the last copy wins, and a reviewer reads the other one.
        raise ValueError("a key appears twice in one object")
    return dict(pairs)


def _no_constant(name: str) -> None:
    raise ValueError("NaN and Infinity are not JSON")


def _describe(error: ValidationError) -> str:
    # The message names the place and the rule, never a value. An unknown
    # key is a value too, so only known field names and indexes are shown.
    first = error.errors(include_input=False, include_url=False)[0]
    parts = [
        str(part) if isinstance(part, int) or part in _FIELDS else "<unknown>"
        for part in first["loc"]
    ]
    return f"{'.'.join(parts) or 'file'}: {first['msg']}"
