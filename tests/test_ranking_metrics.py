"""Recall@k, MRR, and nDCG@k from the ranks of relevant Chunks."""

import math
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from knowledge_service.retrieval.ranking_metrics import (
    InvalidMetricInput,
    mean,
    ndcg_at,
    recall_at,
    reciprocal_rank,
)

ranks_lists = st.lists(
    st.one_of(st.none(), st.integers(min_value=1, max_value=50)),
    min_size=1,
    max_size=6,
)


@pytest.mark.parametrize(
    ("ranks", "k", "expected"),
    [
        ((1,), 1, Fraction(1)),
        ((2,), 1, Fraction(0)),
        ((2,), 5, Fraction(1)),
        ((None,), 10, Fraction(0)),
        ((1, None), 5, Fraction(1, 2)),
        ((3, 7), 5, Fraction(1, 2)),
        ((3, 7), 10, Fraction(1)),
    ],
)
def test_recall_counts_the_relevant_chunks_in_the_top_k(
    ranks: tuple[int | None, ...], k: int, expected: Fraction
) -> None:
    assert recall_at(ranks, k) == expected


@pytest.mark.parametrize(
    ("ranks", "expected"),
    [
        ((1,), Fraction(1)),
        ((4,), Fraction(1, 4)),
        ((None,), Fraction(0)),
        ((None, 3, 2), Fraction(1, 2)),
    ],
)
def test_reciprocal_rank_uses_the_best_relevant_rank(
    ranks: tuple[int | None, ...], expected: Fraction
) -> None:
    assert reciprocal_rank(ranks) == expected


def test_the_mean_is_exact() -> None:
    scores = [Fraction(1), Fraction(1, 3), Fraction(0)]

    assert mean(scores) == Fraction(4, 9)


@pytest.mark.parametrize(
    "ranks",
    [(), (0,), (-1,), (True,), (1.0,), ("1",), "12", None],
)
def test_a_bad_rank_list_is_refused(ranks: object) -> None:
    with pytest.raises(InvalidMetricInput):
        recall_at(ranks, 5)  # pyright: ignore[reportArgumentType]
    with pytest.raises(InvalidMetricInput):
        reciprocal_rank(ranks)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("k", [0, -3, True, 2.0, None])
def test_a_bad_cutoff_is_refused(k: object) -> None:
    with pytest.raises(InvalidMetricInput):
        recall_at((1,), k)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("scores", [[], [0.5], [1], "ab", None])
def test_a_bad_list_of_scores_is_refused(scores: object) -> None:
    with pytest.raises(InvalidMetricInput):
        mean(scores)  # pyright: ignore[reportArgumentType]


@given(ranks=ranks_lists, k=st.integers(min_value=1, max_value=60))
def test_recall_stays_between_zero_and_one_and_grows_with_k(
    ranks: list[int | None], k: int
) -> None:
    recall = recall_at(ranks, k)

    assert Fraction(0) <= recall <= Fraction(1)
    assert recall_at(ranks, k + 1) >= recall


@given(ranks=ranks_lists, k=st.integers(min_value=1, max_value=60))
def test_a_found_chunk_in_the_top_k_shows_in_both_scores(
    ranks: list[int | None], k: int
) -> None:
    # Recall@k is above 0 exactly when the best rank is k or better, which
    # is exactly when the reciprocal rank is at least 1/k.
    assert (recall_at(ranks, k) > 0) == (reciprocal_rank(ranks) >= Fraction(1, k))


# 1 / log2(rank + 1) for ranks 1 to 4, written out by hand.
W1, W2, W3, W4 = 1.0, 1 / math.log2(3), 0.5, 1 / math.log2(5)


@pytest.mark.parametrize(
    ("ranks", "k", "expected"),
    [
        ((1,), 1, 1.0),
        ((2,), 1, 0.0),
        ((2,), 5, W2),
        ((3,), 5, W3),
        ((None,), 10, 0.0),
        ((1, 2), 5, 1.0),
        ((2, 1), 5, 1.0),
        ((2, 4), 3, W2 / (W1 + W2)),
        ((2, 4), 5, (W2 + W4) / (W1 + W2)),
        ((1, None), 5, W1 / (W1 + W2)),
        # Two relevant Chunks but k = 1: the best possible is one at rank 1.
        ((1, 3), 1, 1.0),
    ],
)
def test_ndcg_weights_each_found_chunk_by_its_rank(
    ranks: tuple[int | None, ...], k: int, expected: float
) -> None:
    assert math.isclose(ndcg_at(ranks, k), expected, rel_tol=1e-12)


def test_ranks_2_and_4_give_the_documented_ndcg() -> None:
    assert round(ndcg_at((2, 4), 5), 3) == 0.651


@pytest.mark.parametrize(
    "ranks",
    [(), (0,), (-1,), (True,), (1.0,), ("1",), "12", None, (1, 1), (2, None, 2)],
)
def test_a_bad_rank_list_is_refused_by_ndcg(ranks: object) -> None:
    with pytest.raises(InvalidMetricInput):
        ndcg_at(ranks, 5)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("k", [0, -3, True, 2.0, None])
def test_a_bad_cutoff_is_refused_by_ndcg(k: object) -> None:
    with pytest.raises(InvalidMetricInput):
        ndcg_at((1,), k)  # pyright: ignore[reportArgumentType]


distinct_ranks = st.lists(
    st.one_of(st.none(), st.integers(min_value=1, max_value=50)),
    min_size=1,
    max_size=6,
).filter(
    lambda ranks: (
        len({r for r in ranks if r is not None})
        == len([r for r in ranks if r is not None])
    )
)


@given(ranks=distinct_ranks, k=st.integers(min_value=1, max_value=60))
def test_ndcg_stays_between_zero_and_one(ranks: list[int | None], k: int) -> None:
    assert 0.0 <= ndcg_at(ranks, k) <= 1.0 + 1e-12


@given(ranks=distinct_ranks, k=st.integers(min_value=1, max_value=60))
def test_ndcg_is_above_zero_exactly_when_recall_is(
    ranks: list[int | None], k: int
) -> None:
    assert (ndcg_at(ranks, k) > 0) == (recall_at(ranks, k) > 0)


@given(ranks=distinct_ranks, k=st.integers(min_value=1, max_value=60))
def test_ndcg_is_one_when_the_top_ranks_hold_the_relevant_chunks(
    ranks: list[int | None], k: int
) -> None:
    perfect = list(range(1, len(ranks) + 1))

    assert math.isclose(ndcg_at(perfect, k), 1.0, rel_tol=1e-12)
