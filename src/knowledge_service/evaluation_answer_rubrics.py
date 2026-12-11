"""Answer and abstention rubrics: how good each judged Answer of a run was.

A run asks every case of one split. For each case the caller hands over an
`AnswerJudgment`: whether the system answered or abstained, and the levels
a judge (a person now, a model from M10-T09) gave the Answer. This module
checks each judgment against its case and turns the judgments into scores.

What a caller can rely on:

- **One versioned rubric.** `RUBRIC` holds the words a judge reads for
  every level. `RUBRIC_VERSION` names them and `RUBRIC_SHA256`
  fingerprints them; a test pins both, so changing a word without a new
  version fails. A judgment made under another version is refused.
- **Four separate questions.** Correctness: does the Answer agree with the
  case's expected claims? Completeness: which expected claims does it
  state? Faithfulness: is every statement backed by the Evidence the
  Answer was given? Abstention: did the system answer exactly when the
  case is answerable? Abstention is never judged: it follows from the
  decision and the case's label.
- **What applies.** An abstention has no text to judge, so it carries no
  levels. An Answer to an unanswerable case has no expected claims, so
  only its faithfulness is judged. A judgment that gives a level where
  none applies, or none where one does, is refused.
- **Missing is not zero, and not hidden.** A judge can fail or never run;
  such a dimension is `Missing`. A summary's `mean` leaves it out, its
  `floor` counts it as 0, and both report how many were missing, so a
  judge that fails on the hard cases cannot quietly raise the mean.
- **Exact.** Every score and mean is a `Fraction`, so two runs with the
  same judgments give exactly equal numbers.
- **Per slice.** `score_answers` summarizes the same slices, in the same
  order, as the retrieval scores (`SLICES`).
- **Typed and quiet.** Bad input raises an `AnswerScoringError`, whose
  messages name case IDs and counts, never a Question or a claim.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum, StrEnum
from fractions import Fraction
from types import MappingProxyType
from typing import cast

from knowledge_service.answering.abstention import CaseOutcome, Decision
from knowledge_service.evaluation_datasets import (
    Answerability,
    Claim,
    EvaluationCase,
    Split,
)
from knowledge_service.evaluation_retrieval_metrics import (
    SLICES,
    RetrievalScoringError,
    slice_names,
)

RUBRIC_VERSION = "answer-rubric/1"


class Level(IntEnum):
    """How well an Answer meets one rubric question."""

    NONE = 0
    PARTIAL = 1
    FULL = 2


class Missing(StrEnum):
    """Why a dimension that applies has no level."""

    # The judge was asked and gave no usable level.
    JUDGE_FAILED = "judge_failed"
    # The judge was never asked, such as after a budget stop.
    NOT_JUDGED = "not_judged"


# Read-only, so no code in the process can change what a judge reads
# without a new version.
RUBRIC: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {
        "correctness": MappingProxyType(
            {
                "full": "Every statement agrees with the expected claims.",
                "partial": "The main point agrees with the expected claims,"
                " but a detail is wrong.",
                "none": "The main point contradicts the expected claims"
                " or answers another question.",
            }
        ),
        "completeness": MappingProxyType(
            {
                "covered": "The Answer states this expected claim,"
                " in any language or wording.",
                "not_covered": "The Answer does not state this expected claim.",
            }
        ),
        "faithfulness": MappingProxyType(
            {
                "full": "Every statement is backed by the Evidence"
                " the Answer was given.",
                "partial": "The main point is backed by the Evidence,"
                " but a detail is not.",
                "none": "The main point is not backed by the Evidence"
                " the Answer was given.",
            }
        ),
    }
)


def _rubric_sha256() -> str:
    canonical = json.dumps(
        {
            "version": RUBRIC_VERSION,
            "rubric": {name: dict(levels) for name, levels in RUBRIC.items()},
        },
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


RUBRIC_SHA256 = _rubric_sha256()

# What one dimension holds: a level, a reason it is missing, or None when
# it does not apply. Completeness holds one bool per expected claim.
Judged = Level | Missing | None
Coverage = tuple[bool, ...] | Missing | None
Score = Fraction | Missing | None
_DIMENSIONS = ("correctness", "completeness", "faithfulness")


class AnswerScoringError(ValueError):
    """Judgments or cases cannot be scored."""


class InvalidJudgment(AnswerScoringError):
    """A judgment does not fit its case or the rubric."""


class InvalidCase(AnswerScoringError):
    """A case is not an EvaluationCase as the dataset loader builds it."""


class JudgmentMismatch(AnswerScoringError):
    """The cases and the judgments do not pair up one to one."""


class MixedSplits(AnswerScoringError):
    """The cases of one run come from both `dev` and `test`."""


@dataclass(frozen=True, slots=True)
class AnswerJudgment:
    """What the system decided for one case, and the levels it was given.

    `completeness` holds, in the case's claim order, whether the Answer
    states each expected claim.
    """

    decision: Decision
    correctness: Judged = None
    completeness: Coverage = None
    faithfulness: Judged = None
    rubric_version: str = RUBRIC_VERSION


@dataclass(frozen=True, slots=True)
class AnswerScore:
    """The scores of one case: a Fraction from 0 to 1, Missing, or None."""

    case_id: str
    outcome: CaseOutcome
    correctness: Score
    completeness: Score
    faithfulness: Score


@dataclass(frozen=True, slots=True)
class DimensionSummary:
    """One dimension over one slice.

    `mean` averages the judged cases; `floor` counts each missing one as
    0. Both are None when nothing was judged or missing.
    """

    judged: int
    missing: int
    not_applicable: int
    mean: Fraction | None
    floor: Fraction | None


@dataclass(frozen=True, slots=True)
class AbstentionSummary:
    """How often the decision matched the case's label, over one slice.

    A rate is None when its slice holds no case of that kind.
    """

    correct_answers: int
    correct_abstentions: int
    over_abstentions: int
    unsupported_answers: int
    over_abstention_rate: Fraction | None
    unsupported_answer_rate: Fraction | None


@dataclass(frozen=True, slots=True)
class SliceSummary:
    """Every dimension and the abstentions over one slice."""

    name: str
    cases: int
    correctness: DimensionSummary
    completeness: DimensionSummary
    faithfulness: DimensionSummary
    abstention: AbstentionSummary


@dataclass(frozen=True, slots=True)
class AnswerScores:
    """Every case's scores and every slice's summary for one run of one split."""

    split: Split
    rubric_version: str
    cases: tuple[AnswerScore, ...]
    slices: tuple[SliceSummary, ...]


def score_answer(case: EvaluationCase, judgment: AnswerJudgment) -> AnswerScore:
    """Check one judgment against its case and score it."""
    _check_case(case)
    where = f"case {case.case_id}"
    _check_judgment(where, judgment)
    answerable = case.answerability is Answerability.ANSWERABLE
    answered = judgment.decision is Decision.ANSWER
    # What applies: (correctness, completeness, faithfulness).
    applies = (answered and answerable, answered and answerable, answered)
    values = (judgment.correctness, judgment.completeness, judgment.faithfulness)
    for name, value, needed in zip(_DIMENSIONS, values, applies, strict=True):
        if needed and value is None:
            raise InvalidJudgment(f"{where}: {name} applies and needs a level")
        if not needed and value is not None:
            raise InvalidJudgment(f"{where}: {name} does not apply here")
    return AnswerScore(
        case_id=case.case_id,
        outcome=_outcome(answerable, answered),
        correctness=_level_score(judgment.correctness),
        completeness=_coverage_score(where, judgment.completeness, len(case.claims)),
        faithfulness=_level_score(judgment.faithfulness),
    )


def score_answers(
    cases: Sequence[EvaluationCase], judgments: Mapping[str, AnswerJudgment]
) -> AnswerScores:
    """Score every case of one split, then summarize every slice."""
    checked = _cases(cases)
    split = _one_split(checked)
    _check_pairing(checked, judgments)
    scores = {
        case.case_id: score_answer(case, judgments[case.case_id]) for case in checked
    }
    members = {case.case_id: _check_case(case) for case in checked}
    slices = tuple(
        _slice(
            name,
            [scores[case.case_id] for case in checked if name in members[case.case_id]],
        )
        for name in SLICES
    )
    return AnswerScores(
        split=split,
        rubric_version=RUBRIC_VERSION,
        cases=tuple(scores[case.case_id] for case in checked),
        slices=slices,
    )


def _outcome(answerable: bool, answered: bool) -> CaseOutcome:
    if answerable:
        return CaseOutcome.CORRECT_ANSWER if answered else CaseOutcome.OVER_ABSTENTION
    return (
        CaseOutcome.UNSUPPORTED_ANSWER if answered else CaseOutcome.CORRECT_ABSTENTION
    )


def _level_score(value: Judged) -> Score:
    if type(value) is Level:
        return Fraction(int(value), int(Level.FULL))
    # Missing and None pass through unchanged.
    return cast(Missing | None, value)


def _coverage_score(where: str, value: Coverage, claims: int) -> Score:
    if type(value) is not tuple:
        return cast(Missing | None, value)
    covered = cast(tuple[object, ...], value)
    if len(covered) != claims or any(type(item) is not bool for item in covered):
        raise InvalidJudgment(
            f"{where}: completeness needs one bool for each of {claims} claims"
        )
    return Fraction(sum(1 for item in covered if item), claims)


def _slice(name: str, scores: list[AnswerScore]) -> SliceSummary:
    counts = dict.fromkeys(CaseOutcome, 0)
    for score in scores:
        counts[score.outcome] += 1
    answerable = (
        counts[CaseOutcome.CORRECT_ANSWER] + counts[CaseOutcome.OVER_ABSTENTION]
    )
    unanswerable = (
        counts[CaseOutcome.CORRECT_ABSTENTION] + counts[CaseOutcome.UNSUPPORTED_ANSWER]
    )
    return SliceSummary(
        name=name,
        cases=len(scores),
        correctness=_summary([score.correctness for score in scores]),
        completeness=_summary([score.completeness for score in scores]),
        faithfulness=_summary([score.faithfulness for score in scores]),
        abstention=AbstentionSummary(
            correct_answers=counts[CaseOutcome.CORRECT_ANSWER],
            correct_abstentions=counts[CaseOutcome.CORRECT_ABSTENTION],
            over_abstentions=counts[CaseOutcome.OVER_ABSTENTION],
            unsupported_answers=counts[CaseOutcome.UNSUPPORTED_ANSWER],
            over_abstention_rate=_rate(counts[CaseOutcome.OVER_ABSTENTION], answerable),
            unsupported_answer_rate=_rate(
                counts[CaseOutcome.UNSUPPORTED_ANSWER], unanswerable
            ),
        ),
    )


def _summary(values: list[Score]) -> DimensionSummary:
    judged = [value for value in values if type(value) is Fraction]
    missing = sum(1 for value in values if type(value) is Missing)
    total = sum(judged, Fraction(0))
    return DimensionSummary(
        judged=len(judged),
        missing=missing,
        not_applicable=len(values) - len(judged) - missing,
        mean=total / len(judged) if judged else None,
        floor=total / (len(judged) + missing) if judged or missing else None,
    )


def _rate(count: int, out_of: int) -> Fraction | None:
    return Fraction(count, out_of) if out_of else None


def _check_judgment(where: str, judgment: AnswerJudgment) -> None:
    # Exact types: a subclass could lie about its equality or its value.
    if type(cast(object, judgment)) is not AnswerJudgment:
        raise InvalidJudgment(f"{where}: a judgment must be an AnswerJudgment")
    try:
        version = cast(object, judgment.rubric_version)
        decision = cast(object, judgment.decision)
        levels = (
            ("correctness", cast(object, judgment.correctness)),
            ("faithfulness", cast(object, judgment.faithfulness)),
        )
        coverage = cast(object, judgment.completeness)
    except AttributeError:
        # object.__delattr__ can empty a field of a slotted dataclass.
        raise InvalidJudgment(f"{where}: a field of the judgment is gone") from None
    if type(version) is not str or version != RUBRIC_VERSION:
        raise InvalidJudgment(f"{where}: the judgment uses another rubric version")
    if type(decision) is not Decision:
        raise InvalidJudgment(f"{where}: the decision must be a Decision")
    for name, value in levels:
        if value is not None and type(value) not in (Level, Missing):
            raise InvalidJudgment(f"{where}: {name} must be a Level or Missing")
    if coverage is not None and type(coverage) not in (tuple, Missing):
        raise InvalidJudgment(
            f"{where}: completeness must be a tuple of bools or Missing"
        )


_CHANGED = "a case is not an EvaluationCase as the dataset loader built it"


def _check_case(case: EvaluationCase) -> frozenset[str]:
    """Recheck the fields scoring reads; return the case's slice names."""
    try:
        # slice_names rechecks the type, ID, split, labels, and evidence.
        names = slice_names(case)
        claims = cast(object, case.claims)
        answerable = case.answerability is Answerability.ANSWERABLE
    except AttributeError, RetrievalScoringError:
        raise InvalidCase(_CHANGED) from None
    if (
        type(claims) is not tuple
        or not all(type(claim) is Claim for claim in case.claims)
        or answerable != bool(case.claims)
    ):
        raise InvalidCase(_CHANGED)
    return names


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
    cases: tuple[EvaluationCase, ...], judgments: Mapping[str, AnswerJudgment]
) -> None:
    if type(cast(object, judgments)) is not dict or any(
        type(cast(object, key)) is not str for key in judgments
    ):
        raise JudgmentMismatch("judgments must be a dict keyed by case ID")
    seen: set[str] = set()
    for case in cases:
        if case.case_id in seen:
            raise JudgmentMismatch(f"case {case.case_id} appears twice")
        seen.add(case.case_id)
        if case.case_id not in judgments:
            raise JudgmentMismatch(f"case {case.case_id} has no judgment")
    extra = len(judgments) - len(seen)
    if extra:
        # The keys came from the caller, so they are counted, not repeated.
        raise JudgmentMismatch(f"{extra} judgments name no case of this run")
