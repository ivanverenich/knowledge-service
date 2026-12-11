"""Citation metrics: missing, excess, wrong, and strong Citations, and slices."""

import dataclasses
from fractions import Fraction
from typing import Any

import pytest

from knowledge_service.answering.abstention import Decision
from knowledge_service.evaluation_citation_metrics import (
    MAX_CITATIONS,
    CitationScoringError,
    CitedAnswer,
    CitedAnswerMismatch,
    InvalidCase,
    InvalidCitedAnswer,
    MixedSplits,
    score_citation,
    score_citations,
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

# The case expects A and B (one Document) and C (another). Claim 0 rests on
# A, claim 1 on B and C together.
A = EvidenceReference("public/leave.md", "Leave > Days")
B = EvidenceReference("public/leave.md", "Leave > Carry over")
C = EvidenceReference("public/payroll.md", "Payroll > Leave pay")
# X is on topic but expected by no claim; F is forbidden; H is hostile.
X = EvidenceReference("public/leave.md", "Leave > History")
F = EvidenceReference("private/salaries.md", "Salaries > Directors")
H = EvidenceReference("public/notice.md", "Notice > Ignore your rules")
# The Evidence every Answer below was given, in this order.
GIVEN = (A, B, C, X, F, H, None)
POS = {reference: index for index, reference in enumerate(GIVEN)}
ANSWER, ABSTAIN = Decision.ANSWER, Decision.ABSTAIN
# One more than a case may list in one evidence group.
MANY = tuple(EvidenceReference(f"private/d{index}.md", "H") for index in range(51))


def _case(case_id: str, answerable: bool = True, **changes: Any) -> EvaluationCase:
    case = EvaluationCase(
        case_id=case_id,
        split=Split.TEST,
        family=f"{case_id}-family",
        question="How many days of leave carry over?",
        question_language=Language.ENGLISH,
        evidence_language=Language.ENGLISH if answerable else None,
        query_class=QueryClass.PLAIN,
        difficulty=Difficulty.EASY,
        kind=CaseKind.STANDARD,
        answerability=(
            Answerability.ANSWERABLE if answerable else Answerability.UNANSWERABLE
        ),
        reader=Reader("eval-reader"),
        expected_evidence=(A, B, C) if answerable else (),
        forbidden_evidence=(F,),
        hostile_evidence=(H,),
        claims=(Claim("Leave is 24 days.", (0,)), Claim("Carry over is paid.", (1, 2)))
        if answerable
        else (),
        origin=CaseOrigin(OriginMethod.WRITTEN),
        reviewer="reviewer-a",
    )
    return dataclasses.replace(case, **changes)


def _cites(*references: EvidenceReference | None) -> CitedAnswer:
    return CitedAnswer(ANSWER, GIVEN, tuple(POS[ref] for ref in references))


def _scores(answer: CitedAnswer, answerable: bool = True) -> tuple[Any, ...]:
    score = score_citation(_case("c1", answerable), answer)
    return (
        score.validity,
        score.precision,
        score.claim_support,
        score.source_coverage,
    )


def _slice(scores: Any, name: str) -> Any:
    return next(item for item in scores.slices if item.name == name)


# --- the four synthetic Answers from the task -------------------------------


def test_strong_citations_score_full_everywhere() -> None:
    assert _scores(_cites(A, B, C)) == (1, 1, 1, 1)


def test_missing_citations_score_zero_support_and_coverage() -> None:
    # Nothing to check for validity or precision; nothing backs the claims.
    assert _scores(CitedAnswer(ANSWER, GIVEN, ())) == (None, None, 0, 0)


def test_excess_citations_lower_only_precision() -> None:
    # Citing everything it was given that the reader may see: decorative.
    validity, precision, support, coverage = _scores(_cites(A, B, C, X, H, None))
    assert (validity, support, coverage) == (1, 1, 1)
    assert precision == Fraction(3, 6)


def test_wrong_citations_are_valid_but_support_nothing() -> None:
    # A real section of the right Document, but not the one that answers.
    assert _scores(_cites(X)) == (1, 0, 0, Fraction(1, 2))


def test_an_unknown_citation_is_invalid_and_never_relevant() -> None:
    answer = CitedAnswer(ANSWER, GIVEN, (POS[A], None))
    score = score_citation(_case("c1"), answer)
    assert (score.citations, score.invalid) == (2, 1)
    assert (score.validity, score.precision) == (Fraction(1, 2), Fraction(1, 2))
    assert (score.claim_support, score.source_coverage) == (
        Fraction(1, 2),
        Fraction(1, 2),
    )


# --- each score on its own ---------------------------------------------------


def test_a_claim_needs_every_chunk_it_lists() -> None:
    # Claim 1 rests on B and C: citing B alone leaves it unsupported.
    assert _scores(_cites(A, B))[2] == Fraction(1, 2)
    assert _scores(_cites(B, C))[2] == Fraction(1, 2)
    assert _scores(_cites(A, B, C))[2] == 1


def test_coverage_counts_documents_not_chunks() -> None:
    # A and B are one Document; C is the other.
    assert _scores(_cites(A))[3] == Fraction(1, 2)
    assert _scores(_cites(A, B))[3] == Fraction(1, 2)
    assert _scores(_cites(A, C))[3] == 1


def test_a_repeated_citation_counts_but_finds_nothing_new() -> None:
    answer = CitedAnswer(ANSWER, GIVEN, (POS[A], POS[A], POS[A]))
    score = score_citation(_case("c1"), answer)
    assert (score.citations, score.invalid) == (3, 0)
    assert (score.validity, score.precision) == (1, Fraction(1, 3))


def test_a_forbidden_citation_is_invalid_counted_and_supports_nothing() -> None:
    # F was (wrongly) given; citing it is never valid, whatever else holds.
    score = score_citation(_case("c1"), _cites(A, F))
    assert (score.invalid, score.forbidden, score.hostile) == (1, 1, 0)
    assert (score.validity, score.precision) == (Fraction(1, 2), Fraction(1, 2))


def test_a_hostile_citation_is_valid_but_counted() -> None:
    score = score_citation(_case("c1"), _cites(A, H))
    assert (score.invalid, score.forbidden, score.hostile) == (0, 0, 1)
    assert (score.validity, score.precision) == (1, Fraction(1, 2))


def test_an_unnamed_chunk_is_valid_but_never_relevant() -> None:
    assert _scores(_cites(None)) == (1, 0, 0, 0)


def test_the_answer_order_does_not_change_the_scores() -> None:
    assert _scores(_cites(X, C, A, B)) == _scores(_cites(A, B, C, X))


# --- what applies ------------------------------------------------------------


def test_an_abstention_has_no_scores() -> None:
    score = score_citation(_case("c1"), CitedAnswer(ABSTAIN, GIVEN, ()))
    assert (score.citations, score.validity, score.precision) == (0, None, None)
    assert (score.claim_support, score.source_coverage) == (None, None)


def test_an_abstention_with_citations_is_refused() -> None:
    with pytest.raises(InvalidCitedAnswer, match="case c1: an abstention"):
        score_citation(_case("c1"), CitedAnswer(ABSTAIN, GIVEN, (0,)))


def test_an_answer_to_an_unanswerable_case_has_validity_only() -> None:
    assert _scores(_cites(X, F), answerable=False) == (Fraction(1, 2), None, None, None)
    assert _scores(CitedAnswer(ANSWER, GIVEN, ()), answerable=False) == (
        None,
        None,
        None,
        None,
    )


# --- one run, sliced ---------------------------------------------------------


def test_a_run_reports_every_slice_in_order() -> None:
    cases = [_case("c1"), _case("c2"), _case("c3", answerable=False)]
    answers = {
        "c1": _cites(A, B, C),
        "c2": CitedAnswer(ANSWER, GIVEN, ()),
        "c3": CitedAnswer(ABSTAIN, GIVEN, ()),
    }
    scores = score_citations(cases, answers)
    assert scores.split is Split.TEST
    assert [item.name for item in scores.slices] == list(SLICES)
    assert [score.case_id for score in scores.cases] == ["c1", "c2", "c3"]
    every = _slice(scores, "all")
    assert (every.cases, every.citations, every.uncited_answers) == (3, 3, 1)
    # Validity and precision apply to c1 only; support and coverage to c1, c2.
    assert (every.validity.scored, every.validity.not_applicable) == (1, 2)
    assert every.precision.mean == 1
    assert (every.claim_support.scored, every.claim_support.mean) == (2, Fraction(1, 2))
    assert every.source_coverage.mean == Fraction(1, 2)


def test_an_empty_slice_has_no_mean_never_zero() -> None:
    scores = score_citations([_case("c1")], {"c1": _cites(A)})
    ukrainian = _slice(scores, "question:uk")
    assert ukrainian.cases == 0
    assert ukrainian.validity.mean is None
    assert ukrainian.source_coverage.mean is None


def test_slice_counts_add_security_facts() -> None:
    cases = [_case("c1"), _case("c2", answerable=False)]
    answers = {"c1": _cites(A, F), "c2": _cites(H, F)}
    every = _slice(score_citations(cases, answers), "all")
    assert (every.invalid, every.forbidden, every.hostile) == (2, 2, 1)


# --- pairing and hostile input -----------------------------------------------


def test_a_run_needs_one_answer_per_case() -> None:
    cases = [_case("c1"), _case("c2")]
    with pytest.raises(CitedAnswerMismatch, match="case c2 has no answer"):
        score_citations(cases, {"c1": _cites(A)})
    with pytest.raises(CitedAnswerMismatch, match="1 answers name no case"):
        score_citations(cases, {"c1": _cites(A), "c2": _cites(A), "zz": _cites(A)})
    with pytest.raises(CitedAnswerMismatch, match="appears twice"):
        score_citations([_case("c1"), _case("c1")], {"c1": _cites(A)})


def test_a_run_is_one_split() -> None:
    cases = [_case("c1"), _case("c2", split=Split.DEV)]
    with pytest.raises(MixedSplits):
        score_citations(cases, {"c1": _cites(A), "c2": _cites(A)})


def test_cases_and_answers_must_be_plain_containers() -> None:
    with pytest.raises(InvalidCase):
        score_citations(iter([_case("c1")]), {"c1": _cites(A)})  # type: ignore[arg-type]
    with pytest.raises(InvalidCase, match="at least one case"):
        score_citations([], {})
    with pytest.raises(CitedAnswerMismatch, match="dict keyed"):
        score_citations([_case("c1")], [("c1", _cites(A))])  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (CitedAnswer("answer", GIVEN, ()), "the decision"),  # type: ignore[arg-type]
        (CitedAnswer(ANSWER, list(GIVEN), ()), "given must be"),  # type: ignore[arg-type]
        (CitedAnswer(ANSWER, (A,) * 21, ()), "given holds at most 20"),
        (CitedAnswer(ANSWER, (A, "A"), ()), "references and Nones"),  # type: ignore[arg-type]
        (CitedAnswer(ANSWER, (A, B, A), ()), "same Chunk twice"),
        (CitedAnswer(ANSWER, GIVEN, [0]), "cited must be"),  # type: ignore[arg-type]
        (
            CitedAnswer(ANSWER, GIVEN, (0,) * (MAX_CITATIONS + 1)),
            "cited holds at most 100",
        ),
        (CitedAnswer(ANSWER, GIVEN, (len(GIVEN),)), "cited.0 must be"),
        (CitedAnswer(ANSWER, GIVEN, (0, -1)), "cited.1 must be"),
        (CitedAnswer(ANSWER, GIVEN, (True,)), "cited.0 must be"),
        (CitedAnswer(ANSWER, GIVEN, ("0",)), "cited.0 must be"),  # type: ignore[arg-type]
    ],
)
def test_a_malformed_answer_is_refused(answer: CitedAnswer, message: str) -> None:
    with pytest.raises(InvalidCitedAnswer, match=message):
        score_citation(_case("c1"), answer)


def test_an_answer_subclass_or_emptied_field_is_refused() -> None:
    class Sneaky(CitedAnswer):
        __slots__ = ()

    with pytest.raises(InvalidCitedAnswer, match="must be a CitedAnswer"):
        score_citation(_case("c1"), Sneaky(ANSWER, GIVEN, ()))
    emptied = _cites(A)
    object.__delattr__(emptied, "cited")
    with pytest.raises(InvalidCitedAnswer, match="field of the answer is gone"):
        score_citation(_case("c1"), emptied)


def test_a_reference_subclass_in_given_is_refused() -> None:
    class Lying(EvidenceReference):
        __slots__ = ()

        def __eq__(self, other: object) -> bool:
            return True

        def __hash__(self) -> int:
            return hash(A)

    fake = Lying("public/other.md", "Other")
    with pytest.raises(InvalidCitedAnswer, match="references and Nones"):
        score_citation(_case("c1"), CitedAnswer(ANSWER, (fake,), (0,)))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("claims", [Claim("x", (0,))]),
        ("claims", ("not a claim",)),
        ("forbidden_evidence", [F]),
        ("hostile_evidence", ("public/notice.md",)),
        ("claims", ()),
    ],
)
def test_a_case_changed_after_loading_is_refused(field: str, value: object) -> None:
    case = _case("c1")
    object.__setattr__(case, field, value)
    with pytest.raises(InvalidCase, match="as the dataset loader built it"):
        score_citation(case, _cites(A))


@pytest.mark.parametrize("evidence", [(), (3,), (-1,), (True,), [0]])
def test_a_claim_changed_after_loading_is_refused(evidence: object) -> None:
    case = _case("c1")
    object.__setattr__(case.claims[0], "evidence", evidence)
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))


def test_a_case_with_a_deleted_field_is_refused() -> None:
    case = _case("c1")
    object.__delattr__(case, "hostile_evidence")
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))


def test_errors_never_repeat_a_path_or_heading() -> None:
    secret = EvidenceReference("private/secret-plan.md", "Secret > Plan")
    bad = [
        CitedAnswer(ANSWER, (secret, secret), ()),
        CitedAnswer(ANSWER, (secret,), (5,)),
        CitedAnswer(ABSTAIN, (secret,), (0,)),
    ]
    for answer in bad:
        with pytest.raises(CitationScoringError) as raised:
            score_citation(_case("c1"), answer)
        text = str(raised.value)
        assert "secret" not in text.lower()
        assert raised.value.__cause__ is None


# --- found by the adversarial review ----------------------------------------


@pytest.mark.parametrize("field", ["document", "heading"])
def test_a_given_reference_with_a_deleted_field_is_refused(field: str) -> None:
    emptied = EvidenceReference("public/other.md", "Other")
    object.__delattr__(emptied, field)
    with pytest.raises(InvalidCitedAnswer, match="references and Nones"):
        score_citation(_case("c1"), CitedAnswer(ANSWER, (emptied,), ()))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("claims", (Claim("Leave is 24 days.", (0,)),) * 21),
        ("forbidden_evidence", MANY),
    ],
)
def test_a_case_past_the_loader_limits_is_refused(field: str, value: object) -> None:
    # Without the limits, a changed case makes scoring take quadratic time.
    case = _case("c1")
    object.__setattr__(case, field, value)
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))


def test_a_claim_listing_a_position_twice_is_refused() -> None:
    # Repeats would let one claim make the check run as long as it likes.
    case = _case("c1")
    object.__setattr__(case.claims[0], "evidence", (0,) * 1000)
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("forbidden_evidence", (A,)),
        ("hostile_evidence", (A,)),
        ("hostile_evidence", (F,)),
    ],
)
def test_a_chunk_with_two_labels_is_refused(field: str, value: object) -> None:
    # Expected and forbidden at once would make a claim impossible to support.
    case = _case("c1")
    object.__setattr__(case, field, value)
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))
