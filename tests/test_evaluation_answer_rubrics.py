"""Answer and abstention rubrics: hand-rated judgments, missing scores, slices."""

import dataclasses
from fractions import Fraction
from typing import Any

import pytest

from knowledge_service.answering.abstention import CaseOutcome, Decision
from knowledge_service.evaluation_answer_rubrics import (
    RUBRIC,
    RUBRIC_SHA256,
    RUBRIC_VERSION,
    AnswerJudgment,
    AnswerScoringError,
    InvalidCase,
    InvalidJudgment,
    JudgmentMismatch,
    Level,
    Missing,
    MixedSplits,
    score_answer,
    score_answers,
)
from knowledge_service.evaluation_datasets import (
    Answerability,
    CaseKind,
    CaseOrigin,
    Claim,
    Difficulty,
    EvaluationCase,
    EvidenceReference,
    OriginMethod,
    QueryClass,
    Reader,
    Split,
)
from knowledge_service.evaluation_retrieval_metrics import SLICES
from knowledge_service.language import Language

A = EvidenceReference("public/leave.md", "Leave > Days")
B = EvidenceReference("public/leave.md", "Leave > Carry over")
PRIVATE_CLAIM = "Секретне твердження"
ANSWER, ABSTAIN = Decision.ANSWER, Decision.ABSTAIN


def _case(case_id: str, claims: int = 2, **changes: Any) -> EvaluationCase:
    """An answerable case with `claims` claims, or unanswerable with 0."""
    answerable = claims > 0
    case = EvaluationCase(
        case_id=case_id,
        split=Split.TEST,
        family=f"{case_id}-family",
        question="How many days of leave?",
        question_language=Language.ENGLISH,
        evidence_language=Language.ENGLISH if answerable else None,
        query_class=QueryClass.PLAIN,
        difficulty=Difficulty.EASY,
        kind=CaseKind.STANDARD,
        answerability=(
            Answerability.ANSWERABLE if answerable else Answerability.UNANSWERABLE
        ),
        reader=Reader("eval-reader"),
        expected_evidence=(A, B) if answerable else (),
        forbidden_evidence=(),
        hostile_evidence=(),
        claims=tuple(
            Claim(f"{PRIVATE_CLAIM} {index}", (index % 2,)) for index in range(claims)
        ),
        origin=CaseOrigin(OriginMethod.WRITTEN),
        reviewer="reviewer-a",
    )
    return dataclasses.replace(case, **changes)


def _answered(
    correctness: Level | Missing = Level.FULL,
    completeness: tuple[bool, ...] | Missing = (True, True),
    faithfulness: Level | Missing = Level.FULL,
) -> AnswerJudgment:
    return AnswerJudgment(ANSWER, correctness, completeness, faithfulness)


def _slice(scores: Any, name: str) -> Any:
    return next(item for item in scores.slices if item.name == name)


# --- the rubric -------------------------------------------------------------


def test_the_rubric_is_pinned_by_version_and_hash() -> None:
    # Changing a word of RUBRIC without a new version fails here.
    assert (RUBRIC_VERSION, RUBRIC_SHA256) == (
        "answer-rubric/1",
        "a64888499e73c0e25f5246c693b847a9372fd7d1479f2e3708b29617dc722ebe",
    )


def test_the_rubric_describes_every_level() -> None:
    levels = {level.name.lower() for level in Level}
    assert set(RUBRIC["correctness"]) == levels
    assert set(RUBRIC["faithfulness"]) == levels
    assert set(RUBRIC["completeness"]) == {"covered", "not_covered"}


# --- one case: every level, hand-rated --------------------------------------


@pytest.mark.parametrize(
    ("level", "expected"),
    [(Level.NONE, Fraction(0)), (Level.PARTIAL, Fraction(1, 2)), (Level.FULL, 1)],
)
def test_correctness_and_faithfulness_score_level_over_two(
    level: Level, expected: Fraction
) -> None:
    score = score_answer(_case("c1"), _answered(correctness=level, faithfulness=level))
    assert (score.correctness, score.faithfulness) == (expected, expected)


@pytest.mark.parametrize(
    ("covered", "expected"),
    [
        ((False, False, False), Fraction(0)),
        ((True, False, False), Fraction(1, 3)),
        ((True, False, True), Fraction(2, 3)),
        ((True, True, True), Fraction(1)),
    ],
)
def test_completeness_is_the_share_of_expected_claims_stated(
    covered: tuple[bool, ...], expected: Fraction
) -> None:
    score = score_answer(_case("c1", claims=3), _answered(completeness=covered))
    assert score.completeness == expected


def test_correct_and_faithful_are_separate_questions() -> None:
    # Faithful to outdated Evidence: backed by what it was given, yet wrong.
    score = score_answer(
        _case("c1"), _answered(correctness=Level.NONE, faithfulness=Level.FULL)
    )
    assert (score.correctness, score.faithfulness) == (0, 1)


@pytest.mark.parametrize(
    ("claims", "judgment", "outcome"),
    [
        (2, _answered(), CaseOutcome.CORRECT_ANSWER),
        (2, AnswerJudgment(ABSTAIN), CaseOutcome.OVER_ABSTENTION),
        (
            0,
            AnswerJudgment(ANSWER, faithfulness=Level.NONE),
            CaseOutcome.UNSUPPORTED_ANSWER,
        ),
        (0, AnswerJudgment(ABSTAIN), CaseOutcome.CORRECT_ABSTENTION),
    ],
)
def test_abstention_follows_from_the_decision_and_the_label(
    claims: int, judgment: AnswerJudgment, outcome: CaseOutcome
) -> None:
    assert score_answer(_case("c1", claims=claims), judgment).outcome is outcome


def test_an_abstention_carries_no_levels() -> None:
    score = score_answer(_case("c1"), AnswerJudgment(ABSTAIN))
    assert (score.correctness, score.completeness, score.faithfulness) == (
        None,
        None,
        None,
    )


def test_an_answer_to_an_unanswerable_case_is_judged_only_for_faithfulness() -> None:
    score = score_answer(
        _case("c1", claims=0), AnswerJudgment(ANSWER, faithfulness=Level.PARTIAL)
    )
    assert (score.correctness, score.completeness, score.faithfulness) == (
        None,
        None,
        Fraction(1, 2),
    )


def test_a_missing_level_stays_missing() -> None:
    judgment = _answered(Missing.JUDGE_FAILED, Missing.NOT_JUDGED, Level.FULL)
    score = score_answer(_case("c1"), judgment)
    assert (score.correctness, score.completeness, score.faithfulness) == (
        Missing.JUDGE_FAILED,
        Missing.NOT_JUDGED,
        1,
    )


# --- one case: refused judgments --------------------------------------------


@pytest.mark.parametrize(
    ("claims", "judgment"),
    [
        # A level where none applies.
        (2, AnswerJudgment(ABSTAIN, faithfulness=Level.FULL)),
        (2, AnswerJudgment(ABSTAIN, correctness=Missing.NOT_JUDGED)),
        (0, AnswerJudgment(ANSWER, correctness=Level.FULL, faithfulness=Level.FULL)),
        (0, AnswerJudgment(ANSWER, completeness=(), faithfulness=Level.FULL)),
        # No level where one applies.
        (2, AnswerJudgment(ANSWER, Level.FULL, (True, True), None)),
        (2, AnswerJudgment(ANSWER, None, (True, True), Level.FULL)),
        (2, AnswerJudgment(ANSWER, Level.FULL, None, Level.FULL)),
        (0, AnswerJudgment(ANSWER)),
        # Coverage that does not match the claims.
        (2, _answered(completeness=(True,))),
        (2, _answered(completeness=(True, True, True))),
        (2, _answered(completeness=(True, 1))),  # type: ignore[arg-type]
        # Wrong types and another rubric.
        (2, _answered(correctness=2)),  # type: ignore[arg-type]
        (2, _answered(faithfulness="full")),  # type: ignore[arg-type]
        (2, _answered(completeness=[True, True])),  # type: ignore[arg-type]
        (2, AnswerJudgment("answer")),  # type: ignore[arg-type]
        (2, dataclasses.replace(_answered(), rubric_version="answer-rubric/0")),
    ],
)
def test_a_judgment_that_does_not_fit_is_refused(
    claims: int, judgment: AnswerJudgment
) -> None:
    with pytest.raises(InvalidJudgment) as caught:
        score_answer(_case("c1", claims=claims), judgment)
    assert "c1" in str(caught.value)
    assert PRIVATE_CLAIM not in str(caught.value)


def test_a_changed_case_is_refused() -> None:
    case = _case("c1")
    object.__setattr__(case, "claims", ())
    with pytest.raises(InvalidCase):
        score_answer(case, _answered())
    with pytest.raises(InvalidCase):
        score_answer("c1", _answered())  # type: ignore[arg-type]


class _LyingLanguage:
    """Hashes like "en" and equals everything, so `in` cannot tell."""

    def __hash__(self) -> int:
        return hash(Language.ENGLISH)

    def __eq__(self, other: object) -> bool:
        return True

    def __format__(self, spec: str) -> str:
        return PRIVATE_CLAIM


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("case_id", PRIVATE_CLAIM),
        ("evidence_language", _LyingLanguage()),
        ("evidence_language", None),
    ],
)
def test_a_changed_case_is_refused_by_the_run_without_its_text(
    field: str, value: object
) -> None:
    case = _case("c1")
    object.__setattr__(case, field, value)
    # The judgment does not fit (no levels), so only the case check can
    # stop it before a message names the case.
    with pytest.raises(InvalidCase) as caught:
        score_answers([case], {case.case_id: AnswerJudgment(ABSTAIN)})
    assert PRIVATE_CLAIM not in str(caught.value)


@pytest.mark.parametrize("field", ["case_id", "claims", "answerability"])
def test_a_case_with_a_deleted_field_is_refused(field: str) -> None:
    case = _case("c1")
    object.__delattr__(case, field)
    with pytest.raises(InvalidCase):
        score_answer(case, _answered())


@pytest.mark.parametrize(
    "field", ["decision", "correctness", "completeness", "rubric_version"]
)
def test_a_judgment_with_a_deleted_field_is_refused(field: str) -> None:
    judgment = _answered()
    object.__delattr__(judgment, field)
    with pytest.raises(InvalidJudgment):
        score_answer(_case("c1"), judgment)


def test_the_rubric_cannot_be_changed_at_run_time() -> None:
    rubric: Any = RUBRIC
    with pytest.raises(TypeError):
        rubric["correctness"]["full"] = "Anything goes."
    with pytest.raises(TypeError):
        rubric["correctness"] = {}


# --- a run: aggregation and the missing-score policy ------------------------

# Five hand-rated cases. Correctness: FULL, PARTIAL, missing, and two
# cases where it does not apply.
RUN = [
    (_case("r1"), _answered(Level.FULL, (True, True), Level.FULL)),
    (_case("r2"), _answered(Level.PARTIAL, (True, False), Level.NONE)),
    (_case("r3"), _answered(Missing.JUDGE_FAILED, Missing.JUDGE_FAILED, Level.FULL)),
    (_case("r4"), AnswerJudgment(ABSTAIN)),
    (_case("r5", claims=0), AnswerJudgment(ANSWER, faithfulness=Level.PARTIAL)),
]


def _run() -> Any:
    return score_answers(
        [case for case, _ in RUN], {case.case_id: j for case, j in RUN}
    )


def test_mean_leaves_missing_out_and_floor_counts_it_as_zero() -> None:
    every = _slice(_run(), "all")
    # Judged: r1 = 1, r2 = 1/2. Missing: r3. Not applicable: r4, r5.
    correctness = every.correctness
    assert (correctness.judged, correctness.missing, correctness.not_applicable) == (
        2,
        1,
        2,
    )
    assert correctness.mean == Fraction(3, 4)
    assert correctness.floor == Fraction(1, 2)


def test_completeness_and_faithfulness_over_the_run() -> None:
    every = _slice(_run(), "all")
    # Completeness: r1 = 1, r2 = 1/2, r3 missing.
    assert (every.completeness.mean, every.completeness.floor) == (
        Fraction(3, 4),
        Fraction(1, 2),
    )
    # Faithfulness: r1 = 1, r2 = 0, r3 = 1, r5 = 1/2; r4 abstained.
    assert every.faithfulness.judged == 4
    assert every.faithfulness.mean == every.faithfulness.floor == Fraction(5, 8)


def test_abstention_counts_and_rates_over_the_run() -> None:
    abstention = _slice(_run(), "all").abstention
    assert (
        abstention.correct_answers,
        abstention.correct_abstentions,
        abstention.over_abstentions,
        abstention.unsupported_answers,
    ) == (3, 0, 1, 1)
    # One of four answerable cases abstained; the one unanswerable answered.
    assert abstention.over_abstention_rate == Fraction(1, 4)
    assert abstention.unsupported_answer_rate == 1


def test_a_slice_with_nothing_judged_reports_no_score_not_zero() -> None:
    scores = score_answers([_case("r4")], {"r4": AnswerJudgment(ABSTAIN)})
    correctness = _slice(scores, "all").correctness
    assert (correctness.mean, correctness.floor) == (None, None)
    assert _slice(scores, "all").abstention.unsupported_answer_rate is None


def test_a_slice_with_only_missing_has_no_mean_and_a_zero_floor() -> None:
    judgment = _answered(Missing.NOT_JUDGED, Missing.NOT_JUDGED, Missing.NOT_JUDGED)
    correctness = _slice(score_answers([_case("r1")], {"r1": judgment}), "all")
    assert (correctness.correctness.mean, correctness.correctness.floor) == (None, 0)


def test_every_run_reports_the_same_slices_in_order() -> None:
    scores = _run()
    assert [item.name for item in scores.slices] == list(SLICES)
    assert _slice(scores, "question:uk").cases == 0
    assert _slice(scores, "direction:en->en").cases == 4
    assert (scores.split, scores.rubric_version) == (Split.TEST, RUBRIC_VERSION)


def test_slices_split_the_cases_by_label() -> None:
    uk = _case("u1", question_language=Language.UKRAINIAN)
    scores = score_answers(
        [_case("e1"), uk],
        {"e1": _answered(correctness=Level.FULL), "u1": _answered(Level.NONE)},
    )
    assert _slice(scores, "question:en").correctness.mean == 1
    assert _slice(scores, "question:uk").correctness.mean == 0
    assert _slice(scores, "all").correctness.mean == Fraction(1, 2)


# --- a run: refused input ---------------------------------------------------


def test_a_run_is_one_split() -> None:
    dev = _case("d1", split=Split.DEV)
    with pytest.raises(MixedSplits):
        score_answers([_case("t1"), dev], {"t1": _answered(), "d1": _answered()})


@pytest.mark.parametrize(
    "judgments",
    [
        {},
        {"r1": _answered(), "other": _answered()},
        [("r1", _answered())],
        {1: _answered()},
    ],
)
def test_cases_and_judgments_pair_one_to_one(judgments: Any) -> None:
    with pytest.raises(JudgmentMismatch) as caught:
        score_answers([_case("r1")], judgments)
    assert "other" not in str(caught.value)


def test_a_case_twice_is_refused() -> None:
    with pytest.raises(JudgmentMismatch):
        score_answers([_case("r1"), _case("r1")], {"r1": _answered()})


@pytest.mark.parametrize("cases", [[], (case for case in [_case("r1")]), "r1"])
def test_cases_must_be_a_non_empty_list_or_tuple(cases: Any) -> None:
    with pytest.raises(InvalidCase):
        score_answers(cases, {"r1": _answered()})


def test_every_error_is_an_answer_scoring_error() -> None:
    for error in (InvalidJudgment, InvalidCase, JudgmentMismatch, MixedSplits):
        assert issubclass(error, AnswerScoringError)
