"""Citation metrics: whether an Answer cites the right Evidence, and only it.

A run asks every case of one split. For each case the caller hands over a
`CitedAnswer`: whether the system answered or abstained, the Evidence the
Answer was given, and which of it each Citation points at. This module
checks each one against its case and turns them into four scores.

What a caller can rely on:

- **Four separate scores.** Validity: does each Citation point at Evidence
  the Answer was given and its reader may see? Precision: what share of
  the Citations point at a Chunk the case expects? Claim support: for what
  share of the expected claims does the Answer cite every Chunk the claim
  lists? Source coverage: what share of the expected Documents does it
  cite at least once? Citing everything raises coverage and support but
  lowers precision; citing one strong Chunk raises precision but not
  coverage. No single number can be inflated by decorative Citations.
- **Labels, not IDs.** A Chunk is matched by its Document path and heading
  path (`EvidenceReference`), as the retrieval scores match it.
- **Counted once.** A Citation repeated is still a Citation, but it finds
  nothing new: only its first copy can count as relevant.
- **What applies.** An abstention has no Citations. Validity applies to
  every Answer with Citations; precision applies when the case is
  answerable too; claim support and source coverage apply to every Answer
  to an answerable case, so an Answer with no Citations scores 0 there.
  A score that does not apply is None, never 0, and is left out of means.
- **Security facts are counted.** Citations of the case's forbidden or
  hostile evidence are counted per case and per slice.
- **Exact.** Every score and mean is a `Fraction`.
- **Per slice.** `score_citations` summarizes the same slices, in the same
  order, as the retrieval and Answer scores (`SLICES`).
- **Typed and quiet.** Bad input raises a `CitationScoringError`, whose
  messages name case IDs, positions, and counts, never a path or heading.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import cast

from knowledge_service.answering.abstention import Decision
from knowledge_service.answering.evidence import MAX_EVIDENCE
from knowledge_service.evaluation_datasets import (
    MAX_CLAIMS,
    MAX_REFERENCES,
    Answerability,
    Claim,
    EvaluationCase,
    EvidenceReference,
    Split,
)
from knowledge_service.evaluation_retrieval_metrics import (
    SLICES,
    RetrievalScoringError,
    slice_names,
)

# The most Citations one Answer may list, repeats included.
MAX_CITATIONS = 100

Given = tuple[EvidenceReference | None, ...]
Cited = tuple[int | None, ...]


class CitationScoringError(ValueError):
    """Cited Answers or cases cannot be scored."""


class InvalidCitedAnswer(CitationScoringError):
    """A cited Answer does not fit its case or the rules."""


class InvalidCase(CitationScoringError):
    """A case is not an EvaluationCase as the dataset loader builds it."""


class CitedAnswerMismatch(CitationScoringError):
    """The cases and the cited Answers do not pair up one to one."""


class MixedSplits(CitationScoringError):
    """The cases of one run come from both `dev` and `test`."""


@dataclass(frozen=True, slots=True)
class CitedAnswer:
    """What the system returned for one case, as citation scoring reads it.

    `given` names, in order, the Evidence the Answer was given: each Chunk
    by its reference, or None when no reference can name it. `cited`
    holds, in the Answer's order, the position in `given` of each
    Citation, or None for a Citation that names no Evidence it was given.
    """

    decision: Decision
    given: Given = ()
    cited: Cited = ()


@dataclass(frozen=True, slots=True)
class CitationScore:
    """The scores of one case: a Fraction from 0 to 1, or None."""

    case_id: str
    decision: Decision
    citations: int
    invalid: int
    forbidden: int
    hostile: int
    validity: Fraction | None
    precision: Fraction | None
    claim_support: Fraction | None
    source_coverage: Fraction | None


@dataclass(frozen=True, slots=True)
class MetricSummary:
    """One score over one slice: the mean of the cases where it applies."""

    scored: int
    not_applicable: int
    mean: Fraction | None


@dataclass(frozen=True, slots=True)
class CitationSliceSummary:
    """Every citation score and count over one slice."""

    name: str
    cases: int
    citations: int
    invalid: int
    forbidden: int
    hostile: int
    uncited_answers: int
    validity: MetricSummary
    precision: MetricSummary
    claim_support: MetricSummary
    source_coverage: MetricSummary


@dataclass(frozen=True, slots=True)
class CitationScores:
    """Every case's scores and every slice's summary for one run of one split."""

    split: Split
    cases: tuple[CitationScore, ...]
    slices: tuple[CitationSliceSummary, ...]


def score_citation(case: EvaluationCase, answer: CitedAnswer) -> CitationScore:
    """Check one cited Answer against its case and score it."""
    _check_case(case)
    where = f"case {case.case_id}"
    decision, given, cited = _parts(where, answer)
    if decision is Decision.ABSTAIN and cited:
        raise InvalidCitedAnswer(f"{where}: an abstention has no Citations")
    answerable = case.answerability is Answerability.ANSWERABLE
    answered = decision is Decision.ANSWER
    expected = frozenset(case.expected_evidence)
    forbidden = frozenset(case.forbidden_evidence)
    valid = 0
    relevant: set[EvidenceReference] = set()
    supported_chunks: set[EvidenceReference] = set()
    for position in cited:
        if position is None:
            continue
        reference = given[position]
        if reference in forbidden:
            continue
        valid += 1
        if reference is None:
            continue
        supported_chunks.add(reference)
        if reference in expected:
            relevant.add(reference)
    count = len(cited)
    return CitationScore(
        case_id=case.case_id,
        decision=decision,
        citations=count,
        invalid=count - valid,
        forbidden=_count_in(cited, given, forbidden),
        hostile=_count_in(cited, given, frozenset(case.hostile_evidence)),
        validity=Fraction(valid, count) if answered and count else None,
        precision=(
            Fraction(len(relevant), count)
            if answered and answerable and count
            else None
        ),
        claim_support=(
            _claim_support(case, supported_chunks) if answered and answerable else None
        ),
        source_coverage=(
            _source_coverage(case, supported_chunks)
            if answered and answerable
            else None
        ),
    )


def score_citations(
    cases: Sequence[EvaluationCase], answers: Mapping[str, CitedAnswer]
) -> CitationScores:
    """Score every case of one split, then summarize every slice."""
    checked = _cases(cases)
    split = _one_split(checked)
    _check_pairing(checked, answers)
    scores = {
        case.case_id: score_citation(case, answers[case.case_id]) for case in checked
    }
    members = {case.case_id: slice_names(case) for case in checked}
    slices = tuple(
        _slice(
            name,
            [scores[case.case_id] for case in checked if name in members[case.case_id]],
        )
        for name in SLICES
    )
    return CitationScores(
        split=split,
        cases=tuple(scores[case.case_id] for case in checked),
        slices=slices,
    )


def _claim_support(case: EvaluationCase, cited: set[EvidenceReference]) -> Fraction:
    # A claim is supported only when every Chunk it lists is cited.
    supported = sum(
        1
        for claim in case.claims
        if all(case.expected_evidence[index] in cited for index in claim.evidence)
    )
    return Fraction(supported, len(case.claims))


def _source_coverage(case: EvaluationCase, cited: set[EvidenceReference]) -> Fraction:
    # A source is a Document: any valid Citation of one of its Chunks counts.
    expected = {reference.document for reference in case.expected_evidence}
    covered = expected & {reference.document for reference in cited}
    return Fraction(len(covered), len(expected))


def _count_in(cited: Cited, given: Given, labels: frozenset[EvidenceReference]) -> int:
    return sum(
        1 for position in cited if position is not None and given[position] in labels
    )


def _slice(name: str, scores: list[CitationScore]) -> CitationSliceSummary:
    return CitationSliceSummary(
        name=name,
        cases=len(scores),
        citations=sum(score.citations for score in scores),
        invalid=sum(score.invalid for score in scores),
        forbidden=sum(score.forbidden for score in scores),
        hostile=sum(score.hostile for score in scores),
        uncited_answers=sum(
            1
            for score in scores
            if score.decision is Decision.ANSWER and not score.citations
        ),
        validity=_summary([score.validity for score in scores]),
        precision=_summary([score.precision for score in scores]),
        claim_support=_summary([score.claim_support for score in scores]),
        source_coverage=_summary([score.source_coverage for score in scores]),
    )


def _summary(values: list[Fraction | None]) -> MetricSummary:
    scored = [value for value in values if value is not None]
    return MetricSummary(
        scored=len(scored),
        not_applicable=len(values) - len(scored),
        mean=sum(scored, Fraction(0)) / len(scored) if scored else None,
    )


def _parts(where: str, answer: CitedAnswer) -> tuple[Decision, Given, Cited]:
    """The checked fields of a cited Answer, or raise `InvalidCitedAnswer`."""
    # Exact types: a subclass could lie about its equality, hash, or length.
    if type(cast(object, answer)) is not CitedAnswer:
        raise InvalidCitedAnswer(f"{where}: an answer must be a CitedAnswer")
    try:
        decision = cast(object, answer.decision)
        given = cast(object, answer.given)
        cited = cast(object, answer.cited)
    except AttributeError:
        # object.__delattr__ can empty a field of a slotted dataclass.
        raise InvalidCitedAnswer(f"{where}: a field of the answer is gone") from None
    if type(decision) is not Decision:
        raise InvalidCitedAnswer(f"{where}: the decision must be a Decision")
    checked = _given(where, given)
    return decision, checked, _cited(where, cited, len(checked))


def _given(where: str, given: object) -> Given:
    # A tuple tells the truth about its length and gives the same items
    # every time, so the bound cannot be dodged.
    if type(given) is not tuple:
        raise InvalidCitedAnswer(f"{where}: given must be a tuple")
    items = cast(tuple[object, ...], given)
    if len(items) > MAX_EVIDENCE:
        raise InvalidCitedAnswer(f"{where}: given holds at most {MAX_EVIDENCE} items")
    if any(item is not None and not _is_reference(item) for item in items):
        raise InvalidCitedAnswer(f"{where}: given holds references and Nones only")
    named = [item for item in items if item is not None]
    if len(set(named)) != len(named):
        raise InvalidCitedAnswer(f"{where}: given names the same Chunk twice")
    return cast(Given, items)


def _cited(where: str, cited: object, size: int) -> Cited:
    if type(cited) is not tuple:
        raise InvalidCitedAnswer(f"{where}: cited must be a tuple")
    positions = cast(tuple[object, ...], cited)
    if len(positions) > MAX_CITATIONS:
        raise InvalidCitedAnswer(
            f"{where}: cited holds at most {MAX_CITATIONS} Citations"
        )
    for index, position in enumerate(positions):
        # Exact int: True is an int too, and would point at position 1.
        if position is not None and (
            type(position) is not int or not 0 <= position < size
        ):
            raise InvalidCitedAnswer(
                f"{where}: cited.{index} must be None or a position in given"
            )
    return cast(Cited, positions)


def _is_reference(item: object) -> bool:
    # Exact types only: a subclass could lie about its hash or equality.
    if type(item) is not EvidenceReference:
        return False
    try:
        return type(item.document) is str and type(item.heading) is str
    except AttributeError:
        # object.__delattr__ can empty a field of a slotted dataclass.
        return False


_CHANGED = "a case is not an EvaluationCase as the dataset loader built it"


def _check_case(case: EvaluationCase) -> frozenset[str]:
    """Recheck the fields scoring reads; return the case's slice names."""
    try:
        # slice_names rechecks the type, ID, split, labels, and expected evidence.
        names = slice_names(case)
        intact = _intact(case)
    except AttributeError, RetrievalScoringError:
        raise InvalidCase(_CHANGED) from None
    if not intact:
        raise InvalidCase(_CHANGED)
    return names


def _intact(case: EvaluationCase) -> bool:
    # The loader's own limits, so a changed case cannot make scoring slow.
    groups = (
        cast(object, case.expected_evidence),
        cast(object, case.forbidden_evidence),
        cast(object, case.hostile_evidence),
    )
    if not all(
        type(group) is tuple
        and len(cast(tuple[object, ...], group)) <= MAX_REFERENCES
        and all(_is_reference(item) for item in cast(tuple[object, ...], group))
        for group in groups
    ):
        return False
    every = [item for group in groups for item in cast(tuple[object, ...], group)]
    # A Chunk is expected, forbidden, or hostile: never two of them.
    if len(set(every)) != len(every):
        return False
    claims = cast(object, case.claims)
    if type(claims) is not tuple or len(cast(tuple[object, ...], claims)) > MAX_CLAIMS:
        return False
    size = len(case.expected_evidence)
    for claim in cast(tuple[object, ...], claims):
        if type(claim) is not Claim:
            return False
        evidence = cast(object, claim.evidence)
        if type(evidence) is not tuple:
            return False
        positions = cast(tuple[object, ...], evidence)
        # Distinct positions into at most MAX_REFERENCES Chunks: bounded too.
        if (
            not positions
            or not all(type(index) is int and 0 <= index < size for index in positions)
            or len(set(positions)) != len(positions)
        ):
            return False
    answerable = case.answerability is Answerability.ANSWERABLE
    return answerable == bool(case.claims)


def _cases(cases: Sequence[EvaluationCase]) -> tuple[EvaluationCase, ...]:
    if type(cast(object, cases)) not in (list, tuple):
        raise InvalidCase("cases must be a list or tuple of EvaluationCase")
    checked = tuple(cases)
    if not checked:
        raise InvalidCase("a run needs at least one case")
    for case in checked:
        _check_case(case)
    return checked


def _one_split(cases: tuple[EvaluationCase, ...]) -> Split:
    splits = {case.split for case in cases}
    if len(splits) != 1:
        raise MixedSplits("a run scores the cases of one split only")
    return splits.pop()


def _check_pairing(
    cases: tuple[EvaluationCase, ...], answers: Mapping[str, CitedAnswer]
) -> None:
    if type(cast(object, answers)) is not dict or any(
        type(cast(object, key)) is not str for key in answers
    ):
        raise CitedAnswerMismatch("answers must be a dict keyed by case ID")
    seen: set[str] = set()
    for case in cases:
        if case.case_id in seen:
            raise CitedAnswerMismatch(f"case {case.case_id} appears twice")
        seen.add(case.case_id)
        if case.case_id not in answers:
            raise CitedAnswerMismatch(f"case {case.case_id} has no answer")
    extra = len(answers) - len(seen)
    if extra:
        # The keys came from the caller, so they are counted, not repeated.
        raise CitedAnswerMismatch(f"{extra} answers name no case of this run")
