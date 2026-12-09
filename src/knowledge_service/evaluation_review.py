"""Human review of candidate Evaluation Cases, and release of the kept ones.

The workflow has three moves, and only the middle one is a person's:

1. **Prepare** (`extend_review`, `worksheet`). Every draft of every run file
   gets an entry in the review file, with six checks set to `todo`. The
   worksheet shows each draft beside the text of its evidence.
2. **Review.** A person reads the worksheet and sets each check of an
   entry to `pass` or `fail`, and may give related drafts one family.
3. **Release** (`select_cases`, `release_dataset`). The entries whose six
   checks all pass become Evaluation Cases; the next dataset version is
   written, added to the release log, and read back with `load_dataset`.

What a caller can rely on:

- **Only reviewed cases.** A draft enters only when all six checks pass,
  and only in the exact bytes the person read: each entry holds the
  SHA-256 of its draft, and a changed draft raises `StaleReview`.
- **Checked by machine where a machine can.** Every reference must find
  one Passage of the corpus as it is now; the reader must see the expected
  and hostile evidence and must not see the forbidden evidence
  (`EvidenceMismatch`).
- **Split by family, not by hand.** A case's split comes from a hash of
  its family, so a family never changes split between versions and nobody
  picks which cases are held out. Two kept cases that expect the same
  Chunk must share a family (`SplitLeakage`).
- **Released through the log only.** The dataset file and the log are each
  replaced whole through a rename; nothing is written when the kept cases
  equal the latest version's.
- **Quiet.** Errors name runs, draft and case IDs, checks, and counts,
  never a Question, claim, heading, or Passage text.
"""

import hashlib
import json
import os
import stat
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from knowledge_service.evaluation_datasets import (
    MAX_CASES,
    CaseOrigin,
    Claim,
    CorpusPin,
    DatasetMetadata,
    Difficulty,
    EvaluationCase,
    EvaluationDataset,
    EvidenceReference,
    InvalidEvaluationDataset,
    OriginMethod,
    Reader,
    Split,
    SplitLeakage,
    load_dataset,
)
from knowledge_service.evaluation_generation import DraftCase, Target
from knowledge_service.evaluation_passages import Passage
from knowledge_service.identifiers import EvaluationDatasetId
from knowledge_service.language import Language

REVIEW_FORMAT = 1
MAX_REVIEW_FILE_BYTES = 20_000_000
MAX_RUN_FILE_BYTES = 20_000_000
# About three in ten families are held out for measuring a release.
TEST_SHARE_PERCENT = 30


class InvalidReview(ValueError):
    """A run file, the review file, or the release log breaks a rule."""


class StaleReview(InvalidReview):
    """An entry does not match the draft or corpus it was written for."""


class EvidenceMismatch(InvalidReview):
    """A kept case names evidence the corpus or its reader contradicts."""


class Check(StrEnum):
    """One thing a person confirms before a draft becomes a case."""

    # A colleague could really ask this, in these words.
    NATURAL = "natural"
    # The evidence holds the answer; for an unanswerable case, no Document does.
    EVIDENCE = "evidence"
    # Every claim is true, needed, and supported by the evidence it cites.
    CLAIMS = "claims"
    # The reader may see what the case expects and may not see what it forbids.
    PERMISSIONS = "permissions"
    # The Question and evidence languages are labelled correctly.
    LANGUAGES = "languages"
    # The family names every related draft, so related cases share a split.
    SPLIT = "split"


class Verdict(StrEnum):
    TODO = "todo"
    PASS = "pass"  # noqa: S105
    FAIL = "fail"


@dataclass(frozen=True, slots=True)
class LoadedDraft:
    """One draft read back from a run file, with what identifies its bytes."""

    run: str
    draft: DraftCase
    sha256: str
    # Corpus name -> manifest SHA-256, as the run file recorded them.
    corpus: Mapping[str, str] = field(repr=False)

    @property
    def case_id(self) -> str:
        # Request IDs repeat between runs, so the run name comes first.
        return f"{self.run}-{self.draft.draft_id}"


@dataclass(frozen=True, slots=True)
class Entry:
    """A person's verdicts on one draft."""

    run: str
    draft: str
    draft_sha256: str
    family: str
    verdicts: Mapping[Check, Verdict]

    @property
    def kept(self) -> bool:
        return all(self.verdicts[check] is Verdict.PASS for check in Check)

    @property
    def dropped(self) -> bool:
        return any(verdict is Verdict.FAIL for verdict in self.verdicts.values())


@dataclass(frozen=True, slots=True)
class Review:
    """One reviewer's entries for the dataset of one corpus."""

    corpus: str
    reviewer: str
    entries: tuple[Entry, ...]


@dataclass(frozen=True, slots=True)
class Selection:
    """The cases a review keeps, and the counts of the rest."""

    cases: tuple[EvaluationCase, ...]
    dropped: int
    todo: int


@dataclass(frozen=True, slots=True)
class Released:
    version: int
    path: Path
    sha256: str
    cases: int


# Reading run files back.


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _ReferenceFile(_File):
    document: str
    heading: str


class _ClaimFile(_File):
    text: str
    evidence: list[int] = Field(max_length=50)


class _ReaderFile(_File):
    subject: str
    groups: list[str] = Field(max_length=50)


class _OriginFile(_File):
    method: Literal["generated"]
    generator: str
    prompt_version: str


class _DraftFile(_File):
    id: str
    target: Literal[
        "same-language",
        "cross-language",
        "multi-hop",
        "identifier",
        "table",
        "unanswerable",
        "injection",
        "permission",
    ]
    family: str
    question: str
    question_language: Literal["en", "uk"]
    evidence_language: Literal["en", "uk"] | None
    query_class: str
    difficulty: Literal["easy", "medium", "hard"]
    kind: str
    answerability: str
    reader: _ReaderFile
    expected_evidence: list[_ReferenceFile] = Field(max_length=50)
    forbidden_evidence: list[_ReferenceFile] = Field(max_length=50)
    hostile_evidence: list[_ReferenceFile] = Field(max_length=50)
    claims: list[_ClaimFile] = Field(max_length=20)
    origin: _OriginFile


class _OutcomeFile(BaseModel):
    # Only the draft is read; tokens, cost, and the rest are the run's own.
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)

    request_id: str
    status: str
    draft: _DraftFile | None


class _RunHeader(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)

    corpus: dict[str, str]


class _RunFile(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)

    format: Literal[1]
    run: _RunHeader
    outcomes: list[_OutcomeFile] = Field(max_length=MAX_CASES * 10)


def load_drafts(path: Path) -> tuple[LoadedDraft, ...]:
    """Every draft of one run file, rebuilt and checked as a case would be.

    The run's name is the file's name without `.json`. The labels the file
    shows must be the ones the draft's target gives; anything else means the
    file was edited by hand.
    """
    run = path.name.removesuffix(".json")
    _check_name(run, "a run file's name")
    parsed = _parse(_RunFile, _read_bytes(path, MAX_RUN_FILE_BYTES), f"run {run}")
    loaded: list[LoadedDraft] = []
    for index, outcome in enumerate(parsed.outcomes):
        if outcome.draft is None:
            continue
        item = outcome.draft
        # Checked before it is named in any message.
        _check_name(outcome.request_id, f"run {run}, outcome {index}: the request ID")
        where = f"run {run}, draft {outcome.request_id}"
        if item.id != outcome.request_id:
            raise InvalidReview(f"{where}: the draft ID differs from its request")
        draft = _draft(item, where)
        # Every rule of a verified case; the split and name are placeholders.
        case = _as_case(draft, where, split=Split.DEV, reviewer="check")
        labels = (str(case.query_class), str(case.kind), str(case.answerability))
        if labels != (item.query_class, item.kind, item.answerability):
            raise InvalidReview(
                f"{where}: the labels are not the ones its target gives"
            )
        loaded.append(
            LoadedDraft(
                run=run,
                draft=draft,
                sha256=_fingerprint(item.model_dump(mode="json")),
                corpus=dict(parsed.run.corpus),
            )
        )
    return tuple(loaded)


def _draft(item: _DraftFile, where: str) -> DraftCase:
    try:
        return _built_draft(item)
    except InvalidEvaluationDataset as error:
        failure = f"{where}: {error}"
    # Raised outside `except`, so no earlier error travels with it.
    raise InvalidReview(failure)


def _built_draft(item: _DraftFile) -> DraftCase:
    def references(items: list[_ReferenceFile]) -> tuple[EvidenceReference, ...]:
        return tuple(EvidenceReference(ref.document, ref.heading) for ref in items)

    return DraftCase(
        draft_id=item.id,
        target=Target(item.target),
        family=item.family,
        question=item.question,
        question_language=Language(item.question_language),
        evidence_language=(
            None if item.evidence_language is None else Language(item.evidence_language)
        ),
        difficulty=Difficulty(item.difficulty),
        reader=Reader(item.reader.subject, frozenset(item.reader.groups)),
        expected_evidence=references(item.expected_evidence),
        forbidden_evidence=references(item.forbidden_evidence),
        hostile_evidence=references(item.hostile_evidence),
        claims=tuple(Claim(c.text, tuple(c.evidence)) for c in item.claims),
        origin=CaseOrigin(
            OriginMethod.GENERATED, item.origin.generator, item.origin.prompt_version
        ),
    )


def _as_case(
    draft: DraftCase, where: str, *, split: Split, reviewer: str
) -> EvaluationCase:
    try:
        return draft.as_case(split=split, reviewer=reviewer)
    except InvalidEvaluationDataset as error:
        failure = f"{where}: {error}"
    raise InvalidReview(failure)


def _fingerprint(value: object) -> str:
    canonical = json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


# The review file.


_Verdict = Literal["todo", "pass", "fail"]


class _EntryFile(_File):
    run: str
    draft: str
    draft_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    family: str
    natural: _Verdict
    evidence: _Verdict
    claims: _Verdict
    permissions: _Verdict
    languages: _Verdict
    split: _Verdict


class _ReviewFile(_File):
    format: Literal[1]
    corpus: str
    reviewer: str
    entries: list[_EntryFile] = Field(max_length=MAX_CASES * 10)


def new_review(corpus: str, reviewer: str) -> Review:
    _check_name(corpus, "the corpus")
    _check_name(reviewer, "the reviewer")
    return Review(corpus=corpus, reviewer=reviewer, entries=())


def load_review(path: Path) -> Review:
    parsed = _parse(_ReviewFile, _read_bytes(path, MAX_REVIEW_FILE_BYTES), "review")
    review = new_review(parsed.corpus, parsed.reviewer)
    entries: list[Entry] = []
    seen: set[tuple[str, str]] = set()
    for index, item in enumerate(parsed.entries):
        _check_name(item.run, f"entries.{index}: the run")
        _check_name(item.draft, f"entries.{index}: the draft")
        if (item.run, item.draft) in seen:
            raise InvalidReview(f"entries.{index}: the draft is reviewed twice")
        seen.add((item.run, item.draft))
        _check_name(item.family, f"entries.{index}: the family")
        verdicts = {check: Verdict(getattr(item, str(check))) for check in Check}
        entries.append(
            Entry(item.run, item.draft, item.draft_sha256, item.family, verdicts)
        )
    return replace(review, entries=tuple(entries))


def save_review(path: Path, review: Review) -> None:
    document = {
        "format": REVIEW_FORMAT,
        "corpus": review.corpus,
        "reviewer": review.reviewer,
        "entries": [
            {
                "run": entry.run,
                "draft": entry.draft,
                "draft_sha256": entry.draft_sha256,
                "family": entry.family,
                **{str(check): str(entry.verdicts[check]) for check in Check},
            }
            for entry in review.entries
        ],
    }
    _write_whole(path, json.dumps(document, ensure_ascii=False, indent=2) + "\n")


def extend_review(
    review: Review, drafts: Iterable[LoadedDraft]
) -> tuple[Review, int, int]:
    """Add a `todo` entry for every new draft; reset an entry whose draft changed.

    Returns the review, how many entries were added, and how many were
    reset. A verdict is about the bytes a person read, so a changed draft
    starts again from `todo`; its family is kept.
    """
    by_key = {(entry.run, entry.draft): entry for entry in review.entries}
    added = reset = 0
    for loaded in drafts:
        key = (loaded.run, loaded.draft.draft_id)
        entry = by_key.get(key)
        if entry is not None and entry.draft_sha256 == loaded.sha256:
            continue
        family = loaded.draft.family if entry is None else entry.family
        if entry is None:
            added += 1
        else:
            reset += 1
        by_key[key] = Entry(
            run=loaded.run,
            draft=loaded.draft.draft_id,
            draft_sha256=loaded.sha256,
            family=family,
            verdicts=dict.fromkeys(Check, Verdict.TODO),
        )
    return replace(review, entries=tuple(by_key.values())), added, reset


# Which corpus a draft is about.


def seed_family(document: str) -> str:
    """The family M10-T04 gives every draft made from `document`.

    It is the only trace of the seed Document an unanswerable draft keeps,
    because such a draft names no evidence.
    """
    return f"draft-{hashlib.sha256(document.encode('utf-8')).hexdigest()[:16]}"


def seeds(passages: Iterable[Passage]) -> dict[str, str]:
    """Generated family -> the corpus Document it was made from."""
    return {seed_family(p.document): p.document for p in passages}


def of_corpus(
    drafts: Iterable[LoadedDraft], passages: Iterable[Passage]
) -> tuple[LoadedDraft, ...]:
    """The drafts made from a Document of this corpus."""
    known = seeds(passages)
    return tuple(loaded for loaded in drafts if loaded.draft.family in known)


# The worksheet a person reads.


def worksheet(
    review: Review, drafts: Sequence[LoadedDraft], passages: Iterable[Passage]
) -> str:
    """Markdown with every entry still `todo`: the draft and its evidence text."""
    passages = tuple(passages)
    text_of = {passage.reference: passage.text for passage in passages}
    made_from = seeds(passages)
    by_key = {(d.run, d.draft.draft_id): d for d in drafts}
    lines = [f"# Review worksheet: {review.corpus}", ""]
    pending = [e for e in review.entries if not e.kept and not e.dropped]
    lines += [f"{len(pending)} drafts to review.", ""]
    for entry in pending:
        loaded = by_key.get((entry.run, entry.draft))
        if loaded is None:
            continue
        draft = loaded.draft
        case = draft.as_case(split=Split.DEV, reviewer="check")
        groups = ", ".join(sorted(draft.reader.groups)) or "no groups"
        lines += [
            f"## {entry.run} / {entry.draft}",
            "",
            f"- Target: {draft.target}; kind {case.kind}, {case.answerability},"
            f" query class {case.query_class}, difficulty {draft.difficulty}",
            f"- Languages (question->evidence): {case.direction}",
            f"- Reader: {groups}",
            f"- Made from: `{made_from.get(draft.family, 'another corpus')}`",
            f"- Family: {entry.family}",
            "",
            "Question:",
            "",
            *_quoted(draft.question),
            "",
        ]
        for number, claim in enumerate(draft.claims):
            cited = ", ".join(f"E{index}" for index in claim.evidence)
            lines += [f"Claim {number} (cites {cited}):", "", *_quoted(claim.text), ""]
        for label, references in (
            ("E", draft.expected_evidence),
            ("Forbidden ", draft.forbidden_evidence),
            ("Hostile ", draft.hostile_evidence),
        ):
            for index, reference in enumerate(references):
                text = text_of.get(reference)
                lines += [f"{label}{index}: `{reference.document}`", ""]
                lines += [*_quoted(f"Heading: {reference.heading}"), ""]
                if text is None:
                    lines += [
                        "(This reference finds no Passage in the corpus now.)",
                        "",
                    ]
                else:
                    lines += [*_fenced(text), ""]
    return "\n".join(lines)


def _quoted(text: str) -> list[str]:
    return [f"> {line}" if line else ">" for line in text.splitlines()] or [">"]


def _fenced(text: str) -> list[str]:
    # A fence longer than any backtick run inside, so the text cannot close it.
    longest = run = 0
    for char in text:
        run = run + 1 if char == "`" else 0
        longest = max(longest, run)
    fence = "`" * max(3, longest + 1)
    return [fence + "text", *text.splitlines(), fence]


# From verdicts to cases.


def split_for(family: str) -> Split:
    """The split of every case in `family`: the same for every version."""
    digest = hashlib.sha256(family.encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:8]) % 100
    return Split.TEST if bucket < TEST_SHARE_PERCENT else Split.DEV


def select_cases(
    review: Review,
    drafts: Sequence[LoadedDraft],
    *,
    corpus: CorpusPin,
    passages: Iterable[Passage],
) -> Selection:
    """The Evaluation Cases of every entry whose six checks pass.

    `passages` are the corpus's Passages now; each reference of a kept case
    must find one, and its group decides whether the reader may see it.
    """
    if review.corpus != corpus.name:
        raise InvalidReview("the review is for another corpus")
    passages = tuple(passages)
    group_of = {passage.reference: passage.group for passage in passages}
    made_from = seeds(passages)
    by_key = {(d.run, d.draft.draft_id): d for d in drafts}
    cases: list[EvaluationCase] = []
    for entry in review.entries:
        where = f"run {entry.run}, draft {entry.draft}"
        loaded = by_key.get((entry.run, entry.draft))
        if loaded is None:
            raise StaleReview(f"{where}: no run file holds this draft")
        if loaded.sha256 != entry.draft_sha256:
            raise StaleReview(f"{where}: the draft changed after it was reviewed")
        if not entry.kept:
            continue
        if loaded.draft.family not in made_from:
            raise EvidenceMismatch(f"{where}: the draft was made from another corpus")
        if loaded.corpus.get(corpus.name) != corpus.manifest_sha256:
            raise StaleReview(
                f"{where}: the draft was made from another corpus version"
            )
        draft = replace(loaded.draft, draft_id=loaded.case_id, family=entry.family)
        case = _as_case(
            draft, where, split=split_for(entry.family), reviewer=review.reviewer
        )
        if any(kept.case_id == case.case_id for kept in cases):
            raise InvalidReview(
                f"{where}: another kept draft has case ID {case.case_id}"
            )
        _check_visibility(case, group_of)
        cases.append(case)
    _check_shared_evidence(cases)
    dropped = sum(1 for entry in review.entries if entry.dropped)
    todo = len(review.entries) - len(cases) - dropped
    return Selection(
        cases=tuple(sorted(cases, key=lambda case: case.case_id)),
        dropped=dropped,
        todo=todo,
    )


def _check_visibility(
    case: EvaluationCase, group_of: Mapping[EvidenceReference, str | None]
) -> None:
    def visible(reference: EvidenceReference) -> bool:
        group = group_of[reference]
        return group is None or f"/{group}" in case.reader.groups

    lists = (
        ("expected", case.expected_evidence, True),
        ("hostile", case.hostile_evidence, True),
        ("forbidden", case.forbidden_evidence, False),
    )
    for name, references, must_see in lists:
        for index, reference in enumerate(references):
            where = f"case {case.case_id}: {name} evidence {index}"
            if reference not in group_of:
                raise EvidenceMismatch(f"{where} finds no Passage in the corpus")
            if visible(reference) is not must_see:
                seen = "must see" if must_see else "must not see"
                raise EvidenceMismatch(f"{where}: the reader {seen} it")


def _check_shared_evidence(cases: Sequence[EvaluationCase]) -> None:
    # Two Questions answered by one Chunk are related: tuning on one teaches
    # the other. They must share a family, and so a split.
    first: dict[EvidenceReference, EvaluationCase] = {}
    for case in sorted(cases, key=lambda case: case.case_id):
        for reference in case.expected_evidence:
            earlier = first.setdefault(reference, case)
            if earlier.family != case.family:
                raise SplitLeakage(
                    f"cases {earlier.case_id} and {case.case_id} expect the same"
                    " Chunk; give them one family"
                )


# Releasing a version.


class _ReleaseFile(_File):
    version: int
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class _ReleaseLogFile(_File):
    # A canonical UUID, the only spelling `load_dataset` accepts.
    dataset_id: str = Field(
        pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
    )
    name: str
    releases: list[_ReleaseFile] = Field(min_length=1, max_length=10_000)


def release_dataset(
    cases: Sequence[EvaluationCase],
    *,
    name: str,
    corpus: CorpusPin,
    folder: Path,
    log: Path,
    today: date,
) -> Released | None:
    """Write and release the next version; None when nothing changed.

    The version file is `<folder>/<name>-v<version>.json`. It is written
    before the log, so a stop between the two leaves an unreleased file;
    the next run refuses to replace it until a person deletes it.
    """
    _check_name(name, "the dataset name")
    if not cases:
        raise InvalidReview("nothing to release: no entry passes all six checks")
    releases: list[dict[str, object]] = []
    dataset_id = str(uuid.uuid4())
    if log.exists() or log.is_symlink():
        parsed = _parse(_ReleaseLogFile, _read_bytes(log, MAX_REVIEW_FILE_BYTES), "log")
        if parsed.name != name:
            raise InvalidReview("the release log is for another dataset")
        # The loader's rules, before anything is written.
        versions = [release.version for release in parsed.releases]
        hashes = [release.sha256 for release in parsed.releases]
        if versions != list(range(1, len(versions) + 1)) or len(set(hashes)) != len(
            hashes
        ):
            raise InvalidReview("the release log must list versions 1, 2, 3, ...")
        dataset_id = parsed.dataset_id
        releases = [release.model_dump() for release in parsed.releases]
    version = len(releases) + 1
    parent = None if version == 1 else version - 1
    body = [_case_json(case) for case in cases]
    pin = {"name": corpus.name, "manifest_sha256": corpus.manifest_sha256}
    if releases:
        latest = _released_document(folder / f"{name}-v{version - 1}.json", releases)
        if latest is not None and (latest.get("corpus"), latest.get("cases")) == (
            pin,
            body,
        ):
            return None
    document = {
        "schema_version": 1,
        "dataset_id": dataset_id,
        "name": name,
        "version": version,
        "parent_version": parent,
        "created_on": today.isoformat(),
        "corpus": pin,
        "cases": body,
    }
    raw = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    sha256 = hashlib.sha256(raw).hexdigest()
    # Every dataset rule (both splits, no leakage) before anything is written.
    try:
        EvaluationDataset(
            metadata=DatasetMetadata(
                dataset_id=EvaluationDatasetId(uuid.UUID(dataset_id)),
                name=name,
                version=version,
                parent_version=parent,
                created_on=today,
                corpus=corpus,
                sha256=sha256,
            ),
            cases=tuple(cases),
        )
    except InvalidEvaluationDataset as error:
        failure, kind = str(error), type(error)
    else:
        failure, kind = "", InvalidEvaluationDataset
    if failure:
        raise kind(failure)
    path = folder / f"{name}-v{version}.json"
    if path.exists() or path.is_symlink():
        # It may be a released version of another log; never replace it.
        raise InvalidReview(
            f"{path.name} exists but the log lists {version - 1} versions;"
            " delete it by hand if it is an unreleased leftover"
        )
    _make_folders(folder, log.parent)
    _write_whole(path, raw.decode("utf-8"))
    releases.append({"version": version, "sha256": sha256})
    log_document = {"dataset_id": dataset_id, "name": name, "releases": releases}
    _write_whole(log, json.dumps(log_document, indent=2) + "\n")
    # The proof: the released file passes every rule of the loader.
    load_dataset(path, releases=log)
    return Released(version=version, path=path, sha256=sha256, cases=len(cases))


def _case_json(case: EvaluationCase) -> dict[str, object]:
    def references(items: tuple[EvidenceReference, ...]) -> list[dict[str, str]]:
        return [{"document": r.document, "heading": r.heading} for r in items]

    return {
        "id": case.case_id,
        "split": str(case.split),
        "family": case.family,
        "question": case.question,
        "question_language": str(case.question_language),
        "evidence_language": (
            None if case.evidence_language is None else str(case.evidence_language)
        ),
        "query_class": str(case.query_class),
        "difficulty": str(case.difficulty),
        "kind": str(case.kind),
        "answerability": str(case.answerability),
        "reader": {
            "subject": case.reader.subject,
            "groups": sorted(case.reader.groups),
        },
        "expected_evidence": references(case.expected_evidence),
        "forbidden_evidence": references(case.forbidden_evidence),
        "hostile_evidence": references(case.hostile_evidence),
        "claims": [
            {"text": claim.text, "evidence": list(claim.evidence)}
            for claim in case.claims
        ],
        "origin": {
            "method": str(case.origin.method),
            "generator": case.origin.generator,
            "prompt_version": case.origin.prompt_version,
        },
        "reviewer": case.reviewer,
    }


def _released_document(
    path: Path, releases: Sequence[Mapping[str, object]]
) -> dict[str, object] | None:
    """The latest version's JSON, only if its bytes are the ones released."""
    try:
        raw = _read_bytes(path, MAX_REVIEW_FILE_BYTES)
    except InvalidReview:
        return None
    if hashlib.sha256(raw).hexdigest() != releases[-1]["sha256"]:
        return None
    document: object = json.loads(raw.decode("utf-8"))
    return cast(dict[str, object], document) if type(document) is dict else None


# Files.


def _check_name(value: str, what: str) -> None:
    try:
        CorpusPin(value, "0" * 64)
    except InvalidEvaluationDataset:
        failure = f"{what} must be lowercase words joined by hyphens"
    else:
        failure = ""
    if failure:
        raise InvalidReview(failure)


def _read_bytes(path: Path, limit: int) -> bytes:
    # A pipe would block the read; the open file must be a regular one.
    failure = ""
    raw = b""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                failure = f"{path.name} is not a regular file"
            else:
                raw = file.read(limit + 1)
    except OSError as error:
        failure = f"{path.name} cannot be read: {type(error).__name__}"
    if not failure and len(raw) > limit:
        failure = f"{path.name} is larger than {limit} bytes"
    if failure:
        raise InvalidReview(failure)
    return raw


def _parse[T: BaseModel](model: type[T], raw: bytes, what: str) -> T:
    # Every error is raised outside its `except`, so no parser error, which
    # holds the file's text, travels with it.
    failure = f"{what}: the file is not valid UTF-8 JSON"
    try:
        document = json.loads(raw.decode("utf-8"), parse_constant=_no_constant)
    except ValueError, RecursionError:
        pass
    else:
        try:
            return model.model_validate(document)
        except ValidationError as error:
            first = error.errors(include_input=False, include_url=False)[0]
            # An unknown key is file content too, so only field names show.
            place = ".".join(
                str(part) if isinstance(part, int) or part in _FIELDS else "<unknown>"
                for part in first["loc"]
            )
            place = place or "file"
            failure = f"{what}: {place}: {first['msg']}"
        except RecursionError:
            failure = f"{what}: the file is nested too deeply"
    raise InvalidReview(failure)


_FIELDS = frozenset(
    name
    for model in (
        _ReferenceFile,
        _ClaimFile,
        _ReaderFile,
        _OriginFile,
        _DraftFile,
        _OutcomeFile,
        _RunFile,
        _RunHeader,
        _EntryFile,
        _ReviewFile,
        _ReleaseFile,
        _ReleaseLogFile,
    )
    for name in model.model_fields
)


def _no_constant(name: str) -> None:
    raise ValueError("NaN and Infinity are not JSON")


def _make_folders(*folders: Path) -> None:
    # Both before either file, so a missing folder cannot leave a dataset
    # file written and its release unrecorded.
    failure = ""
    try:
        for folder in folders:
            folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        failure = f"a release folder cannot be made: {type(error).__name__}"
    if failure:
        raise InvalidReview(failure)


def _write_whole(path: Path, text: str) -> None:
    partial = path.with_name(path.name + ".partial")
    failure = ""
    try:
        with partial.open("w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        # A rename replaces the old file whole: a reader sees old or new.
        partial.replace(path)
    except (OSError, UnicodeEncodeError) as error:
        failure = f"{path.name} cannot be written: {type(error).__name__}"
        partial.unlink(missing_ok=True)
    if failure:
        raise InvalidReview(failure)
