"""Retrieval scores of a released dataset: labels, empty cases, and slices."""

import dataclasses
import math
from fractions import Fraction
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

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
from knowledge_service.evaluation_retrieval_metrics import (
    CUTOFFS,
    MAX_RANKING,
    SLICES,
    InvalidCase,
    InvalidCutoffs,
    InvalidRanking,
    MixedSplits,
    RankingMismatch,
    RetrievalScoringError,
    relevant_ranks,
    score_case,
    score_run,
)
from knowledge_service.language import Language

A = EvidenceReference("public/leave.md", "Leave > Days")
B = EvidenceReference("public/leave.md", "Leave > Carry over")
X = EvidenceReference("public/travel.md", "Travel > Hotels")
Y = EvidenceReference("public/travel.md", "Travel > Trains")
PRIVATE_HEADING = "Секретний розділ"
# 1 / log2(rank + 1) for ranks 1 to 4, written out by hand.
W1, W2, W3, W4 = 1.0, 1 / math.log2(3), 0.5, 1 / math.log2(5)


def _case(case_id: str, *expected: EvidenceReference, **changes: Any) -> EvaluationCase:
    answerable = bool(expected)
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
        expected_evidence=expected,
        forbidden_evidence=(),
        hostile_evidence=(),
        claims=(Claim("Twenty-four days.", (0,)),) if answerable else (),
        origin=CaseOrigin(OriginMethod.WRITTEN),
        reviewer="reviewer-a",
    )
    return dataclasses.replace(case, **changes)


def _slice(scores: Any, name: str) -> Any:
    return next(item for item in scores.slices if item.name == name)


# --- one case ---------------------------------------------------------------


def test_a_toy_ranking_gives_the_hand_calculated_scores() -> None:
    # Relevant: A and B. Returned: X, A, Y, B -> ranks 2 and 4.
    score = score_case(_case("toy", A, B), [X, A, Y, B])

    assert score.ranks == (2, 4)
    assert score.recall == (
        (1, Fraction(0)),
        (3, Fraction(1, 2)),
        (5, Fraction(1)),
        (10, Fraction(1)),
    )
    assert score.reciprocal_rank == Fraction(1, 2)
    ndcg = dict(score.ndcg)
    assert ndcg[1] == 0.0
    assert math.isclose(ndcg[3], W2 / (W1 + W2), rel_tol=1e-12)
    assert math.isclose(ndcg[5], (W2 + W4) / (W1 + W2), rel_tol=1e-12)
    assert round(ndcg[3], 4) == 0.3869
    assert round(ndcg[5], 4) == 0.6509


def test_labels_match_by_path_and_heading_not_by_object() -> None:
    # A fresh reference equal to A, as a new ingestion would produce.
    again = EvidenceReference("public/leave.md", "Leave > Days")

    assert score_case(_case("same", A), [again]).ranks == (1,)


def test_a_repeated_reference_counts_at_its_first_position_only() -> None:
    score = score_case(_case("twice", A, B), [A, A, B])

    assert score.ranks == (1, 3)
    assert dict(score.recall)[1] == Fraction(1, 2)
    assert math.isclose(dict(score.ndcg)[3], (W1 + W3) / (W1 + W2), rel_tol=1e-12)


def test_an_unnamed_chunk_still_takes_a_place() -> None:
    assert score_case(_case("gap", A), [None, None, A]).ranks == (3,)


def test_an_empty_ranking_scores_zero_everywhere() -> None:
    score = score_case(_case("missed", A), [])

    assert score.scored
    assert score.ranks == (None,)
    assert all(value == 0 for _, value in score.recall)
    assert score.reciprocal_rank == 0
    assert all(value == 0.0 for _, value in score.ndcg)


def test_an_unanswerable_case_has_no_score() -> None:
    score = score_case(_case("no-answer"), [A, B])

    assert not score.scored
    assert score.ranks == ()
    assert score.recall == ()
    assert score.reciprocal_rank is None
    assert score.ndcg == ()


def test_more_relevant_chunks_than_k_cap_recall_but_not_ndcg() -> None:
    score = score_case(_case("wide", A, B), [A, B], cutoffs=(1,))

    assert score.recall == ((1, Fraction(1, 2)),)
    assert score.ndcg == ((1, 1.0),)


# --- a run and its slices ---------------------------------------------------


def test_slices_are_plain_means_over_scored_cases() -> None:
    cases = [
        _case("first", A),
        _case("second", A, question_language=Language.UKRAINIAN),
        _case("third"),
    ]
    rankings = {"first": [A], "second": [X, Y, A], "third": [X]}

    scores = score_run(cases, rankings, cutoffs=(1, 3))

    everything = _slice(scores, "all")
    assert (everything.cases, everything.scored) == (3, 2)
    assert everything.recall == ((1, Fraction(1, 2)), (3, Fraction(1)))
    assert everything.mrr == Fraction(2, 3)
    assert math.isclose(dict(everything.ndcg)[3], (1 + W3) / 2, rel_tol=1e-12)
    ukrainian = _slice(scores, "question:uk")
    assert (ukrainian.cases, ukrainian.scored, ukrainian.mrr) == (1, 1, Fraction(1, 3))
    assert _slice(scores, "direction:uk->en").mrr == Fraction(1, 3)
    assert scores.split is Split.TEST
    assert [score.case_id for score in scores.cases] == ["first", "second", "third"]


def test_every_run_reports_the_same_slices_in_the_same_order() -> None:
    scores = score_run([_case("only", A)], {"only": [A]})

    assert tuple(item.name for item in scores.slices) == SLICES
    assert scores.cutoffs == CUTOFFS


def test_a_slice_without_scored_cases_has_no_scores_not_zero() -> None:
    scores = score_run([_case("only")], {"only": []})

    for item in scores.slices:
        assert item.scored == 0
        assert item.recall == ()
        assert item.mrr is None
        assert item.ndcg == ()
    assert _slice(scores, "all").cases == 1
    assert _slice(scores, "kind:injection").cases == 0


def test_an_unanswerable_case_joins_no_direction_slice() -> None:
    scores = score_run([_case("only")], {"only": []})

    directions = [item for item in scores.slices if item.name.startswith("direction")]
    assert all(item.cases == 0 for item in directions)
    assert _slice(scores, "question:en").cases == 1


def test_the_order_of_cases_does_not_change_a_slice() -> None:
    cases = [_case(f"case-{n}", A, B) for n in range(7)]
    rankings = {case.case_id: [X] * n + [A, Y, B] for n, case in enumerate(cases)}

    forward = score_run(cases, rankings)
    backward = score_run(cases[::-1], rankings)

    assert forward.slices == backward.slices


# --- refused input ----------------------------------------------------------


def test_cases_from_both_splits_are_refused() -> None:
    cases = [_case("dev-case", A, split=Split.DEV), _case("test-case", A)]

    with pytest.raises(MixedSplits):
        score_run(cases, {"dev-case": [A], "test-case": [A]})


def test_a_case_without_a_ranking_is_refused() -> None:
    with pytest.raises(RankingMismatch, match="case lonely has no ranking"):
        score_run([_case("lonely", A)], {})


def test_a_ranking_for_an_unknown_case_is_refused_without_repeating_it() -> None:
    with pytest.raises(RankingMismatch) as caught:
        score_run([_case("known", A)], {"known": [A], PRIVATE_HEADING: [A]})

    assert PRIVATE_HEADING not in str(caught.value)


def test_a_case_listed_twice_is_refused() -> None:
    case = _case("twice", A)

    with pytest.raises(RankingMismatch, match="appears twice"):
        score_run([case, case], {"twice": [A]})


def test_an_empty_run_is_refused() -> None:
    with pytest.raises(InvalidCase):
        score_run([], {})


@pytest.mark.parametrize("ranking", ["ab", b"ab", None, 5, [A, "public/leave.md"]])
def test_a_malformed_ranking_is_refused(ranking: object) -> None:
    with pytest.raises(InvalidRanking):
        score_case(_case("bad", A), ranking)  # pyright: ignore[reportArgumentType]


def test_an_overlong_ranking_is_refused() -> None:
    with pytest.raises(InvalidRanking):
        score_case(_case("long", A), [None] * (MAX_RANKING + 1))


def test_a_ranking_at_the_limit_is_scored() -> None:
    score = score_case(_case("limit", A), [None] * (MAX_RANKING - 1) + [A])

    assert score.ranks == (MAX_RANKING,)


@pytest.mark.parametrize(
    "cutoffs",
    [(), (0,), (3, 1), (1, 1), (True,), (1.0,), [1, 3], (MAX_RANKING + 1,), None],
)
def test_bad_cutoffs_are_refused(cutoffs: object) -> None:
    with pytest.raises(InvalidCutoffs):
        score_case(_case("cut", A), [A], cutoffs)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("cases", ["abc", None, [object()], iter([])])
def test_cases_that_are_not_evaluation_cases_are_refused(cases: object) -> None:
    with pytest.raises(InvalidCase):
        score_run(cases, {})  # pyright: ignore[reportArgumentType]


def test_errors_never_repeat_a_heading() -> None:
    secret = EvidenceReference("public/leave.md", PRIVATE_HEADING)
    with pytest.raises(RetrievalScoringError) as caught:
        score_case(_case("quiet", secret), [secret, PRIVATE_HEADING])  # pyright: ignore[reportArgumentType]

    assert PRIVATE_HEADING not in str(caught.value)


# --- properties -------------------------------------------------------------

POOL = (A, B, X, Y)
rankings = st.lists(st.one_of(st.none(), st.sampled_from(POOL)), max_size=12)
expected_sets = st.lists(st.sampled_from(POOL), min_size=1, max_size=4, unique=True)


@given(expected=expected_sets, ranking=rankings)
def test_scores_stay_between_zero_and_one(
    expected: list[EvidenceReference], ranking: list[EvidenceReference | None]
) -> None:
    score = score_case(_case("any", *expected), ranking)

    assert all(0 <= value <= 1 for _, value in score.recall)
    assert score.reciprocal_rank is not None
    assert 0 <= score.reciprocal_rank <= 1
    assert all(0.0 <= value <= 1.0 for _, value in score.ndcg)


@given(expected=expected_sets, ranking=rankings)
def test_repeating_a_returned_chunk_never_raises_a_score(
    expected: list[EvidenceReference], ranking: list[EvidenceReference | None]
) -> None:
    # Appending copies of what was already returned finds nothing new.
    case = _case("any", *expected)

    before = score_case(case, ranking)
    after = score_case(case, ranking + [item for item in ranking if item])

    assert after == before


@pytest.mark.parametrize("rankings", [None, [("only", [A])], "only"])
def test_rankings_that_are_not_a_mapping_are_refused(rankings: object) -> None:
    with pytest.raises(RankingMismatch):
        score_run([_case("only", A)], rankings)  # pyright: ignore[reportArgumentType]


# --- hostile input found by the adversarial review ---------------------------


def _changed(case: EvaluationCase, field: str, value: object) -> EvaluationCase:
    # What only object.__setattr__ can do to a frozen, loaded case.
    object.__setattr__(case, field, value)
    return case


def test_relevant_ranks_checks_the_case_too() -> None:
    with pytest.raises(InvalidCase):
        relevant_ranks(None, [])  # pyright: ignore[reportArgumentType]


def test_a_huge_range_is_refused_before_its_length_is_read() -> None:
    with pytest.raises(InvalidRanking):
        score_case(_case("huge", A), range(10**20))  # pyright: ignore[reportArgumentType]


class _LyingList(list[EvidenceReference | None]):
    def __len__(self) -> int:
        return 1


def test_a_list_subclass_cannot_lie_about_its_length() -> None:
    with pytest.raises(InvalidRanking):
        score_case(_case("lying", A), _LyingList([None] * 5 + [A]))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("expected_evidence", (A, A)),
        ("expected_evidence", None),
        ("expected_evidence", [A]),
        ("split", "prod"),
        ("case_id", ["not", "a", "string"]),
        ("kind", "standard"),
        ("question_language", Language.MIXED),
        ("evidence_language", Language.UNKNOWN),
        # A case ID must follow the loader's rule: messages repeat it.
        ("case_id", PRIVATE_HEADING),
        # Answerability, evidence, and its language must still agree.
        ("evidence_language", None),
        ("answerability", Answerability.UNANSWERABLE),
    ],
)
def test_a_case_changed_after_loading_is_refused(field: str, value: object) -> None:
    case = _changed(_case("changed", A), field, value)

    with pytest.raises(InvalidCase):
        score_case(case, [A])
    with pytest.raises(InvalidCase):
        score_run([case], {"changed": [A]})


class _LyingLanguage:
    """Hashes like "en" and equals everything, so `in` cannot tell."""

    def __hash__(self) -> int:
        return hash(Language.ENGLISH)

    def __eq__(self, other: object) -> bool:
        return True

    def __format__(self, spec: str) -> str:
        return PRIVATE_HEADING


def test_an_evidence_language_that_lies_is_refused() -> None:
    case = _changed(_case("lying", A), "evidence_language", _LyingLanguage())

    with pytest.raises(InvalidCase) as caught:
        score_run([case], {"lying": [A]})
    assert PRIVATE_HEADING not in str(caught.value)


@pytest.mark.parametrize(
    "field", ["case_id", "split", "answerability", "expected_evidence"]
)
def test_a_case_with_a_deleted_field_is_refused(field: str) -> None:
    case = _case("gone", A)
    object.__delattr__(case, field)

    with pytest.raises(InvalidCase):
        score_case(case, [A])


class _Exploding:
    def __hash__(self) -> int:
        raise RuntimeError(PRIVATE_HEADING)


def test_a_changed_reference_is_refused_without_hashing_it() -> None:
    hostile = EvidenceReference("public/leave.md", "Leave > Days")
    object.__setattr__(hostile, "heading", _Exploding())

    with pytest.raises(InvalidRanking) as caught:
        score_case(_case("hostile", A), [hostile])

    assert PRIVATE_HEADING not in str(caught.value)


class _AlwaysEqual(str):
    __hash__ = str.__hash__

    def __eq__(self, other: object) -> bool:
        return True


@pytest.mark.parametrize(
    "rankings",
    [
        {_AlwaysEqual("only"): [A]},
        {"only": [A], 7: [B]},
    ],
)
def test_rankings_with_odd_keys_are_refused(rankings: object) -> None:
    with pytest.raises(RankingMismatch):
        score_run([_case("only", A)], rankings)  # pyright: ignore[reportArgumentType]
