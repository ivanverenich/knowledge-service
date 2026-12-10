# M10-T06 — Implement retrieval metrics

Task: [M10-T06 — Implement retrieval metrics](../curriculum/milestones/M10-evaluation-and-observability/M10-T06-implement-retrieval-metrics.md)

Українська версія: [M10-T06-implement-retrieval-metrics.uk.md](M10-T06-implement-retrieval-metrics.uk.md)

## What you will do

In M10-T05 you released the first reviewed Evaluation Cases. Each case names the Chunks that answer its Question. Nothing yet turns a search result into a score against those cases. In this lesson you write the scorer: give it the list of Chunks a search returned for each case, and it tells you how well the search did, per case and per group of cases.

A concrete example. A case expects two Chunks, A and B. The search returns four Chunks in this order: X, A, Y, B. The scorer says:

| Score | Value | Why |
|---|---|---|
| Recall@1 | 0 | nothing relevant in the top 1 |
| Recall@3 | 1/2 | A is in the top 3, B is not |
| Recall@5 | 1 | both are in the top 5 |
| Reciprocal rank | 1/2 | the first relevant Chunk is at place 2 |
| nDCG@3 | 0.3869 | A at place 2 earns 0.631, the best possible is 1 + 0.631 |
| nDCG@5 | 0.6509 | A and B earn 0.631 + 0.431, the best possible is 1 + 0.631 |

Then it averages such scores over groups of cases called slices: every Ukrainian Question, every case asked in Ukrainian and answered from English, every table question, and so on. Later lessons compare these numbers between runs to catch a search that got worse.

This lesson includes coding. Steps 2 to 7 write code and tests: nDCG in the existing metrics module, one new module, and two test files. Step 1 is reading and predicting. Step 8 adds a documentation section, and Step 9 runs the checks, breaks the code on purpose, and records the evidence. Nothing here touches a database, a network, or a paid model.

| What the task asks | Where it is done |
|---|---|
| State the invariant, the expected failure, and who owns retries and authorization | Step 1; block 7 below |
| Recall@k, MRR, and nDCG | Blocks 2 and 3; Steps 2 and 5 |
| Stable relevance labels | Blocks 1 and 3; Step 5 |
| Empty behaviour | Block 4; Steps 4 and 5 |
| Per-slice aggregation | Block 5; Step 5 |
| Success, boundary, and typed failure tests | Steps 3 and 7; block 6 |
| Known toy rankings give hand-calculated scores | Block 2; Steps 3 and 7 |
| What would falsify the design | Reflection question 6 |

Terms you will need:

- **Ranking**: the ordered list of Chunks one search returned for one Question. Place 1 is the top result.
- **Relevant Chunk**: a Chunk the case's `expected_evidence` names, so a good search should return it.
- **Cut-off (k)**: how many top places a score looks at. Recall@5 looks at the top 5.
- **Recall@k**: the share of the relevant Chunks found in the top k. Two relevant, one found: 1/2.
- **Reciprocal rank and MRR**: 1 divided by the place of the first relevant Chunk (place 4 gives 1/4, nothing found gives 0). MRR, the mean reciprocal rank, is its average over many cases.
- **nDCG@k** (normalized discounted cumulative gain): a score that rewards relevant Chunks more the higher they rank, scaled so the best possible order scores 1. Block 2 works through it.
- **Slice**: a named group of cases, such as `question:uk` (every case asked in Ukrainian). A slice score is the average over its cases.
- **Unanswerable case**: a case whose correct outcome is "the corpus does not say". It expects no Chunks.

## Before you begin

This section explains every choice the code depends on. Each block shows a concrete situation, what goes wrong without the choice, and what the code does instead.

### 1. A label names a Chunk by path and heading, not by its ID

The scorer must decide, for every returned Chunk, whether the case expects it. This block explains why it compares names a person can read instead of database IDs.

**The situation.** Your released case expects one Chunk of `kubernetes/en/concepts/workloads/pods/init-containers.md` under the heading `Init containers > Understanding init containers`. The dataset was released on Tuesday. On Wednesday you import the corpus again into a fresh evaluation database.

| Moment | The database | The released case | A label by Chunk ID would say |
|---|---|---|---|
| Tuesday | the Chunk has ID `0193…a1` | expects that Chunk | relevant = `0193…a1` |
| Wednesday, after a fresh import | the same text now has ID `0193…f7` | unchanged (released files never change) | the search returns `0193…f7`; no label matches; score 0 |

**The hidden fact.** A Chunk ID is created when the Chunk is stored. A fresh import creates new IDs for the same text, so an ID says nothing about which text it was. The released dataset cannot follow, because a released version never changes (M10-T01).

**How bad it is here.** Every score would drop to zero after any re-import, and nobody could tell that from a real failure of the search.

**The fix.** M10-T01 already made the dataset name each Chunk by `EvidenceReference`, a small frozen value holding the Document path and the heading path. The scorer translates nothing: whoever runs the search (the runner in M10-T11) turns each returned Chunk into an `EvidenceReference`, and the scorer compares references. Two references are equal when both fields are equal, so a reference built on Wednesday equals the one released on Tuesday.

```python
# Was (imagined): labels by database ID.
relevant = {chunk_id_from_tuesday}
found = returned_chunk.chunk_id in relevant  # False after a re-import

# Became: labels by what a person can find again.
EvidenceReference("public/leave.md", "Leave > Days") == EvidenceReference(
    "public/leave.md", "Leave > Days"
)  # True, whichever import made the Chunk
```

Every relevant Chunk counts the same (gain 1), because the dataset records only "expected" or "not expected", never "very relevant" versus "somewhat relevant". Grades would need a new dataset version with a new field.

Analogy: finding a library book by title and shelf, not by the barcode sticker. Re-label the library and every barcode changes, but the title and shelf still find the book.

### 2. The three scores on one toy ranking

The three scores answer different questions about the same ranking. This block works them out by hand so the tests' numbers are not magic.

**The situation.** The case from "What you will do": relevant Chunks A and B; the search returns X, A, Y, B. First, the scorer finds the place of each relevant Chunk: A is at 2, B is at 4. Those places, `(2, 4)`, are all the three scores need.

**Recall@k** counts how many of the places are k or better, divided by how many relevant Chunks there are. At k = 3 only place 2 counts: 1/2.

**Reciprocal rank** is 1 divided by the best place: 1/2. If nothing were found it would be 0.

**nDCG@k** gives each found Chunk a weight that shrinks with its place: 1 / log2(place + 1).

| Place | Weight 1 / log2(place + 1) |
|---|---|
| 1 | 1 / log2(2) = 1 |
| 2 | 1 / log2(3) = 0.6309 |
| 3 | 1 / log2(4) = 0.5 |
| 4 | 1 / log2(5) = 0.4307 |

Add the weights of the relevant Chunks found in the top k. Then divide by the best total this case could get: its relevant Chunks at places 1, 2, and so on. With two relevant Chunks the best total is 1 + 0.6309 = 1.6309.

| k | Found weights | Divided by the best | nDCG@k |
|---|---|---|---|
| 1 | none | 0 / 1 (the best of one place is 1) | 0 |
| 3 | 0.6309 (A) | 0.6309 / 1.6309 | 0.3869 |
| 5 | 0.6309 + 0.4307 | 1.0616 / 1.6309 | 0.6509 |

**The hidden fact.** Recall ignores order inside the top k: A at place 1 or place 3 gives the same Recall@3. nDCG cares about order. That is why you report both: a change that moves the right Chunk from place 3 to place 1 shows up in nDCG and MRR, not in Recall@3.

**One honest edge.** When a case has more relevant Chunks than k, Recall@k cannot reach 1: two relevant Chunks and k = 1 give at most 1/2. nDCG@k can still reach 1, because its best total only counts k places. Both are the standard definitions; the docs say so, and a test pins it.

Recall and reciprocal rank stay exact fractions, as in M05-T08 (`retrieval/ranking_metrics.py`), so two runs with the same places give exactly equal numbers. nDCG needs a logarithm, so it is a float. It is summed with `math.fsum`, which rounds once at the end, so the order of the terms never changes the result.

### 3. A Chunk returned twice counts once, and an unnamed Chunk still takes a place

A real ranking can hold two Chunks with the same name, and Chunks with no name at all. This block shows both and why the positions must stay honest.

**The situation.** Chunking splits a long section into several Chunks, and each piece keeps the section's heading path. So a search can return two Chunks that both read `public/leave.md` + `Leave > Days`. And a Chunk with no heading above it cannot be named by an `EvidenceReference` at all; the runner hands it over as `None`.

**What goes wrong with naive counting.** Take a case expecting A and B, and the ranking A, A, B:

| Rule | Places counted | Recall@2 | Reciprocal rank |
|---|---|---|---|
| count every copy | A at 1, A at 2, B at 3 | 2/2, though B is not in the top 2 | 1 |
| last copy wins | A at 2, B at 3 | 1/2 | 1/2, though A was the top result |
| **first copy wins** (chosen) | A at 1, B at 3 | 1/2 | 1 |

Counting every copy can also push nDCG above 1.

And for `None`: if the runner simply dropped unnamed Chunks, a ranking `None, None, A` would become `A`, and A would jump from place 3 to place 1.

**The hidden fact.** The scores only see places. Anything that shifts or duplicates a place changes the score without the search changing.

**The fix.** The scorer walks the ranking once, numbering every item from 1, `None` included, and remembers only the first place of each reference:

```python
first: dict[EvidenceReference, int] = {}
for position, reference in enumerate(_ranking(case.case_id, ranking), start=1):
    if reference is not None:
        first.setdefault(reference, position)
```

`setdefault` stores a value only when the key is new, so a later copy changes nothing. As a second guard, `ndcg_at` refuses two relevant Chunks at the same place, which would push nDCG above 1.

Analogy: a race result. A runner who crosses the line twice is placed where they first crossed, and a runner without a bib number still pushes everyone behind them down a place.

### 4. An unanswerable case has no retrieval score, and an empty slice has no score at all

Some cases expect nothing, and some slices hold no case. This block shows why "no score" must not become 0 or 1.

**The situation.** M10-T04 generates `unanswerable` cases: the corpus does not hold the answer, so `expected_evidence` is empty. Suppose a run has three cases: two answerable ones with reciprocal ranks 1 and 1/3, and one unanswerable.

| Rule for the unanswerable case | MRR of the run | What it claims |
|---|---|---|
| score it 0 | (1 + 1/3 + 0) / 3 = 4/9 | the search got worse because the dataset has more unanswerable cases |
| score it 1 | (1 + 1/3 + 1) / 3 = 7/9 | the search got better for the same reason |
| **leave it out** (chosen) | (1 + 1/3) / 2 = 2/3 | only cases with something to find count |

**The hidden fact.** Recall is "found divided by relevant". With zero relevant Chunks that is 0 / 0: not 0, not 1, simply undefined. The existing `recall_at` refuses an empty list for exactly this reason. Whether the system correctly says "I don't know" is an Answer question (abstention, M10-T07), not a retrieval one.

The same goes for a slice. Today the released dataset has 3 cases, so most slices, such as `kind:injection`, hold none. If an empty slice reported 0, M10-T13's regression check would compare 0 with a baseline and see a fall that never happened.

**The fix.**

| Input | Result |
|---|---|
| unanswerable case | `ranks == ()`, `recall == ()`, `reciprocal_rank is None`, `ndcg == ()`; counted in its slices' `cases`, not in `scored` |
| answerable case, empty ranking | scores 0 everywhere: the search really found nothing |
| slice with no scored case | `recall == ()`, `mrr is None`, `ndcg == ()`, `scored == 0` |

An unanswerable case has no evidence language, so it joins no `direction:` slice.

### 5. Slices: the same list every run, one split per run

An overall average hides where a search is weak. This block shows a real example from this project and the two rules that make slice numbers comparable.

**The situation.** In M05-T08 dense search scored MRR 0.866 over all cases. The slices told a different story: `en->uk` 0.625 and `uk->en` 0.533. The overall number looked fine while cross-language Questions were the weak spot.

**Rule 1: always the same 18 slices, in the same order.** `SLICES` is a fixed tuple: `all`; `question:en` and `question:uk`; the four directions `en->en`, `en->uk`, `uk->en`, `uk->uk`; the five query classes; the three difficulties; the three kinds. Empty slices stay in the report (block 4). So two reports always line up row by row, and a slice cannot silently vanish between runs.

**Rule 2: a slice is the plain mean over its scored cases** (each case counts once). It also reports how many cases it holds (`cases`) and how many were scored (`scored`), so a reader can see that `kind:permission` rests on two cases and not trust it too much.

**Rule 3: one split per run.** The `dev` split is for tuning; `test` is held out (M10-T05). Here is what averaging both does (illustrative numbers):

| Moment | What you do | What the mixed number shows |
|---|---|---|
| Week 1 | measure dev + test together: MRR 0.70 | — |
| Week 2 | tune the search while looking at the dev cases | dev rises to 0.90, test stays at 0.70 |
| Week 2 report | mixed MRR 0.80 | "the search improved by 0.10", though held-out cases did not move |

So `score_run` refuses cases from both splits with `MixedSplits`, and the result records which split it scored.

Analogy: a school report. One average grade hides a failing subject, so the report lists every subject, always in the same order, and never mixes the practice test with the final exam.

### 6. Hostile input: what the adversarial review found

Before writing this guide, the prototype was attacked by an independent reviewer. It found no wrong score, but it did find inputs that crashed with an untyped error or leaked a planted marker. This block shows the main one and then the rest briefly.

**The main finding: a length that lies.** The first version accepted any `Sequence` as a ranking, checked `len(ranking) <= 1000`, then walked the ranking again to score it.

| Step | The first version | What actually happened |
|---|---|---|
| 1 | `len(ranking)` | a list subclass answered 1 |
| 2 | bound check passes | — |
| 3 | iterate to score | 2,000,001 items came out; the bound meant nothing |

A real `range(10**20)` also crashed `len()` with `OverflowError`, not a typed error.

**The hidden fact.** `len()`, `==`, and `hash()` call methods of the object. For a plain `list`, `tuple`, `str`, or a dataclass made of them, Python's own code answers. For any subclass, the subclass's code answers, and it can say anything.

**The fix, was and became:**

```python
# Was: any Sequence, walked twice.
if len(ranking) > MAX_RANKING: ...
for position, reference in enumerate(ranking, start=1): ...

# Became: exactly a list or tuple, copied once, then only the copy is used.
if type(ranking) not in (list, tuple):
    raise InvalidRanking(...)
items = tuple(ranking)
```

The other findings, each with what we do now:

- **A changed case.** A frozen `EvaluationCase` can still be changed with `object.__setattr__`, for example two equal expected references, which made `ndcg_at` raise its own error type. Now `_check_case` rechecks every field the scorer reads and raises `InvalidCase`.
- **A changed reference.** A heading replaced by an object whose `hash()` raises made the scorer crash and repeat the object's message. Now a reference counts only when its two fields are exactly `str`.
- **`relevant_ranks` skipped the case check.** It is public, so it now checks the case itself.
- **Odd rankings keys.** A `str` subclass that equals everything could pair with any case. Now `rankings` must be exactly a `dict` with exactly `str` keys.

Each finding has a regression test in Step 7, and each of those tests failed against the first version.

### 7. The invariant, the expected failure, and the owners

The task asks you to state these before editing. Here they are for this lesson, so Step 1 can check your own version against them.

- **Invariant.** For one split of a released dataset and one ranking per case, the scores depend only on the places of the expected references: the same rankings always give the same numbers, every score is between 0 and 1, and every report has the same 18 slices in the same order.
- **Expected failure.** A caller error: a missing ranking, cases from both splits, a ranking that is not a list or tuple. Each raises a `RetrievalScoringError` subclass naming case IDs and counts only.
- **Retries.** None. The scorer is a pure function: no network, no database, no clock. A failed call changes nothing and is simply called again with fixed input.
- **Authorization.** Not here. Search enforces who may see what (M07), and the runner (M10-T11) searches as each case's reader. A forbidden Chunk in a ranking does not change these scores; counting leaks is the security metric's job (M10-T08 and M10-T13). This is a known limit, and the docs say it.

## Step 1 — Read and predict

**No coding in this step.** You read the code this lesson builds on and write down what you expect, so you can compare later.

Read these, in this order:

- `src/knowledge_service/retrieval/ranking_metrics.py`: `recall_at`, `reciprocal_rank`, `mean`, and the private `_check_ranks`. You will add `ndcg_at` next to them.
- `src/knowledge_service/evaluation_datasets.py`: `EvidenceReference` and `EvaluationCase`, especially `expected_evidence`, `split`, `direction`, and `_check_answerability`.
- `score_slices` in `src/knowledge_service/retrieval/evaluation_dataset.py`: the M05 slice code for the bilingual seed dataset. The new module does the same job for the released datasets, with nDCG, empty behaviour, and more slices.

Then write down, in a scratch note for the evidence file:

1. The invariant, expected failure, and owners in your own words (compare with block 7).
2. Your prediction: for relevant A and B and ranking B, X, A, what are Recall@1, Recall@3, the reciprocal rank, and nDCG@3? (Answer at the end of Step 3.)

**Check:** you can explain why an unanswerable case is left out of the mean instead of scoring 0.

## Step 2 — Add nDCG to the ranking metrics

**Coding step.** You add `ndcg_at` to the module that already holds Recall@k and the reciprocal rank.

**In plain words.** This function takes the places where a case's relevant Chunks were found and a cut-off, and returns the nDCG score from block 2. It refuses the same bad input as its neighbours, plus two relevant Chunks claiming the same place. After this step all three scores live in one small module.

| What changes | Why |
|---|---|
| module docstring describes nDCG and why it is a float | the module's contract stays in one place |
| `import math` | `log2` and `fsum` |
| `_check_cutoff`, shared by `recall_at` and `ndcg_at` | one rule for k instead of two copies |
| `ndcg_at` | the new score |
| `_weight` | 1 / log2(place + 1) in one place |

Replace `src/knowledge_service/retrieval/ranking_metrics.py` with:

```python
"""Recall@k, MRR, and nDCG@k: how well one ranked list found the relevant Chunks.

All three scores start from the same input: for one case, the rank of each
relevant Chunk in the list a search returned, counted from 1, or None when
the Chunk was not returned at all.

- **Recall@k** is the share of a case's relevant Chunks found in the top
  `k`. A case with two relevant Chunks, ranked 1 and missed, has Recall@5
  of 1/2.
- **Reciprocal rank** is 1 divided by the rank of the first relevant Chunk,
  or 0 when none was found. Ranked 1 gives 1, ranked 4 gives 1/4. The mean
  over many cases is the MRR (mean reciprocal rank).
- **nDCG@k** gives each relevant Chunk found in the top `k` the weight
  1 / log2(rank + 1), so rank 1 is worth 1 and rank 3 is worth 0.5, then
  divides by the best weight the case could get: its relevant Chunks at
  ranks 1, 2, 3, and so on. Ranks 2 and 4 of two relevant Chunks give
  (0.631 + 0.431) / (1 + 0.631) = 0.651 at k = 5.

Recall and the reciprocal rank are exact fractions, so two runs with equal
ranks always give equal scores, and a mean never drifts in the last digit.
nDCG needs a logarithm, so it is a float, summed with `math.fsum`, whose
result does not depend on the order of the terms. Bad input raises
`InvalidMetricInput`, whose message never repeats a value.
"""

import math
from collections.abc import Sequence
from fractions import Fraction
from typing import cast


class InvalidMetricInput(ValueError):
    """A rank list or a cut-off breaks the rules of the metric."""


def recall_at(ranks: Sequence[int | None], k: int) -> Fraction:
    """Return the share of relevant Chunks ranked at `k` or better."""
    _check_ranks(ranks)
    _check_cutoff(k)
    found = sum(1 for rank in ranks if rank is not None and rank <= k)
    return Fraction(found, len(ranks))


def reciprocal_rank(ranks: Sequence[int | None]) -> Fraction:
    """Return 1 / the best rank of a relevant Chunk, or 0 if none was found."""
    _check_ranks(ranks)
    found = [rank for rank in ranks if rank is not None]
    return Fraction(1, min(found)) if found else Fraction(0)


def ndcg_at(ranks: Sequence[int | None], k: int) -> float:
    """Return nDCG@k: the found relevant Chunks, weighted by how high they rank."""
    _check_ranks(ranks)
    _check_cutoff(k)
    found = [rank for rank in ranks if rank is not None]
    # Two Chunks cannot share one rank; if they did, nDCG could pass 1.
    if len(set(found)) != len(found):
        raise InvalidMetricInput("two relevant Chunks cannot share a rank")
    gained = math.fsum(_weight(rank) for rank in found if rank <= k)
    best = math.fsum(_weight(rank) for rank in range(1, min(k, len(ranks)) + 1))
    return gained / best


def mean(scores: Sequence[Fraction]) -> Fraction:
    """Return the exact average of one score over several cases."""
    # Checked at run time too, because a caller may pass any object.
    if isinstance(scores, (str, bytes)) or not isinstance(
        cast(object, scores), Sequence
    ):
        raise InvalidMetricInput("scores must be a sequence of fractions")
    if not scores:
        raise InvalidMetricInput("a mean needs at least one score")
    if any(type(score) is not Fraction for score in scores):
        raise InvalidMetricInput("every score must be a Fraction")
    return sum(scores, Fraction(0)) / len(scores)


def _weight(rank: int) -> float:
    return 1 / math.log2(rank + 1)


def _check_cutoff(k: int) -> None:
    # bool is an int, so `True` would otherwise pass as a cut-off of 1.
    if type(k) is not int or k < 1:
        raise InvalidMetricInput("k must be a positive int")


def _check_ranks(ranks: Sequence[int | None]) -> None:
    # A string is a sequence too, of characters, not ranks.
    if isinstance(ranks, (str, bytes)) or not isinstance(cast(object, ranks), Sequence):
        raise InvalidMetricInput("ranks must be a sequence")
    if not ranks:
        raise InvalidMetricInput("a case needs at least one relevant Chunk")
    for rank in ranks:
        if rank is not None and (type(rank) is not int or rank < 1):
            raise InvalidMetricInput("a rank must be None or an int from 1")
```

Two details. The best total uses `min(k, len(ranks))` places: a case with 2 relevant Chunks cannot do better than places 1 and 2, and with k = 1 not better than place 1. And `found` holds no `None`, so `set(found)` only compares real places.

**Check:** `uv run python -c "from knowledge_service.retrieval.ranking_metrics import ndcg_at; print(round(ndcg_at((2, 4), 5), 4))"` prints `0.6509`.

## Step 3 — Test nDCG with hand-calculated values

**Coding step.** You add nDCG tests to the existing test file.

**In plain words.** These tests feed the function places you can work out on paper and compare the result with the number you worked out. Then three property tests throw many random place lists at it and check rules that must always hold: the score stays between 0 and 1, it is above 0 exactly when something was found in the top k, and a perfect order always scores 1.

| Test | What it pins |
|---|---|
| `test_ndcg_weights_each_found_chunk_by_its_rank` | eleven hand-calculated cases, including the `(1, 3)` at k = 1 edge from block 2 |
| `test_ranks_2_and_4_give_the_documented_ndcg` | the 0.651 the docstring promises |
| `test_a_bad_rank_list_is_refused_by_ndcg` | the old bad inputs plus two Chunks at one place |
| `test_a_bad_cutoff_is_refused_by_ndcg` | 0, negative, `True`, float, `None` |
| three property tests | 0..1, agrees with Recall on "found anything", perfect order is 1 |

`W1` to `W4` are the weights from block 2's table. The tests compare floats with `math.isclose(..., rel_tol=1e-12)`, because 0.6309… cannot be written exactly.

Replace `tests/test_ranking_metrics.py` with:

```python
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
```

**Check:** `uv run pytest tests/test_ranking_metrics.py -q` prints `62 passed`.

Answer to Step 1's prediction: ranking B, X, A gives places A = 3, B = 1. Recall@1 = 1/2, Recall@3 = 1, reciprocal rank = 1, nDCG@3 = (1 + 0.5) / (1 + 0.6309) = 0.9197.

## Step 4 — Start the new module: contract, errors, and result values

**Coding step.** You create `src/knowledge_service/evaluation_retrieval_metrics.py` and write its first third: the docstring, constants, error types, and the three result values.

**In plain words.** This part says what the module promises and what it hands back. A case gets a score record with its places and its three scores. A slice gets a record with its averages and how many cases it holds. A run gets both lists, plus which split and which cut-offs it used.

| Name | What it holds or means |
|---|---|
| `CUTOFFS` | `(1, 3, 5, 10)`, the same cut-offs M05 used |
| `MAX_RANKING` | 1,000: the longest ranking and the largest cut-off |
| `SLICES` | the 18 slice names in fixed order (block 5) |
| `Ranking` | the type of one ranking: references and `None` |
| `RetrievalScoringError` | the parent of every error here, a `ValueError` |
| `InvalidRanking`, `InvalidCutoffs`, `InvalidCase`, `RankingMismatch`, `MixedSplits` | one type per kind of caller mistake |
| `CaseScore` | `ranks`, `recall` and `ndcg` as `(k, value)` pairs, `reciprocal_rank`; `scored` is false for an unanswerable case |
| `SliceScore` | `cases`, `scored`, mean `recall`, `mrr`, mean `ndcg`; empty or `None` when nothing was scored |
| `RetrievalScores` | `split`, `cutoffs`, every `CaseScore`, every `SliceScore` |

Scores are stored as `(k, value)` pairs in a tuple rather than a dict, so the frozen values stay hashable and keep the cut-off order.

Create `src/knowledge_service/evaluation_retrieval_metrics.py` with:

```python
"""Retrieval scores for a released Evaluation Dataset: Recall@k, MRR, nDCG@k.

A caller searches every case of one split and hands over, per case ID, the
ranking the search returned: each returned Chunk named by its Document path
and heading path (`EvidenceReference`), or None for a Chunk no reference
can name. This module turns the rankings into scores.

What a caller can rely on:

- **Stable labels.** A Chunk is relevant when the case's
  `expected_evidence` names it. The label comes from the released dataset
  and is matched by path and heading, never by Chunk ID, so re-ingesting
  the corpus keeps every label. Every relevant Chunk has the same weight:
  the dataset records no grades.
- **Counted once.** A reference that appears twice in a ranking counts at
  its first position; the later copy fills a place but finds nothing new.
  A None fills a place too, so no position shifts.
- **Empty behaviour.** A case with no expected evidence (an unanswerable
  case) has no retrieval score: it is counted in its slices but left out
  of every mean. A slice with no scored case has no scores, never 0. An
  empty ranking for an answerable case scores 0 everywhere.
- **Per slice.** `score_run` scores every case, then the same slices in
  the same order on every run: all cases, each question language, each
  language direction, each query class, each difficulty, and each kind.
  A slice is the plain mean over its scored cases.
- **One split.** A run scores `dev` or `test`, never both.
- **Plain input only.** Cases and each ranking must be a `list` or a
  `tuple`, and the rankings a `dict` keyed by `str` case IDs. Every case
  is checked again before it is scored, because only checked values can
  promise that a hash, an equality, or a length tells the truth.
- **Typed and quiet.** Bad input raises a `RetrievalScoringError`, whose
  messages name case IDs and counts, never a Question or a heading.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import cast

from knowledge_service.evaluation_datasets import (
    CaseKind,
    Difficulty,
    EvaluationCase,
    EvidenceReference,
    QueryClass,
    Split,
)
from knowledge_service.language import Language
from knowledge_service.retrieval.ranking_metrics import (
    mean,
    ndcg_at,
    recall_at,
    reciprocal_rank,
)

CUTOFFS = (1, 3, 5, 10)
# The longest ranking scored; a search returning more is a caller's bug.
MAX_RANKING = 1000

_LANGUAGES = (Language.ENGLISH, Language.UKRAINIAN)
# Every run reports these slices in this order, empty ones included, so two
# reports always line up row by row.
SLICES = (
    "all",
    *(f"question:{asked}" for asked in _LANGUAGES),
    *(f"direction:{asked}->{found}" for asked in _LANGUAGES for found in _LANGUAGES),
    *(f"class:{value}" for value in QueryClass),
    *(f"difficulty:{value}" for value in Difficulty),
    *(f"kind:{value}" for value in CaseKind),
)

Ranking = Sequence[EvidenceReference | None]


class RetrievalScoringError(ValueError):
    """Rankings, cut-offs, or cases cannot be scored."""


class InvalidRanking(RetrievalScoringError):
    """A ranking is not a list of references and Nones, or is too long."""


class InvalidCutoffs(RetrievalScoringError):
    """The cut-offs are not increasing positive ints."""


class InvalidCase(RetrievalScoringError):
    """A case is not an EvaluationCase as the dataset loader builds it."""


class RankingMismatch(RetrievalScoringError):
    """The cases and the rankings do not pair up one to one."""


class MixedSplits(RetrievalScoringError):
    """The cases of one run come from both `dev` and `test`."""


@dataclass(frozen=True, slots=True)
class CaseScore:
    """The scores of one case.

    `ranks` holds, for each expected reference in the case's order, its
    first position in the ranking, or None when it is missing. A case with
    no expected evidence is not scored: `recall` and `ndcg` are empty and
    `reciprocal_rank` is None.
    """

    case_id: str
    ranks: tuple[int | None, ...]
    recall: tuple[tuple[int, Fraction], ...]
    reciprocal_rank: Fraction | None
    ndcg: tuple[tuple[int, float], ...]

    @property
    def scored(self) -> bool:
        """True when the case expects evidence, so it has scores."""
        return bool(self.ranks)


@dataclass(frozen=True, slots=True)
class SliceScore:
    """The mean scores over the scored cases of one slice.

    `cases` counts every case in the slice, `scored` only those with
    expected evidence. With no scored case, `recall` and `ndcg` are empty
    and `mrr` is None.
    """

    name: str
    cases: int
    scored: int
    recall: tuple[tuple[int, Fraction], ...]
    mrr: Fraction | None
    ndcg: tuple[tuple[int, float], ...]


@dataclass(frozen=True, slots=True)
class RetrievalScores:
    """Every case's scores and every slice's means for one run of one split."""

    split: Split
    cutoffs: tuple[int, ...]
    cases: tuple[CaseScore, ...]
    slices: tuple[SliceScore, ...]
```

**Check:** `uv run python -c "from knowledge_service.evaluation_retrieval_metrics import SLICES; print(len(SLICES))"` prints `18`.

## Step 5 — Score one case, then a whole run

**Coding step.** You append the scoring functions to the new module.

**In plain words.** First the scorer finds where each expected Chunk first appears in the ranking. From those places it computes the three scores at every cut-off, or no scores when the case expects nothing. For a whole run it checks the input, scores every case, puts each case into its slices, and averages each slice over the cases that have scores.

| Function | What it does |
|---|---|
| `relevant_ranks` | the first place of each expected reference, `None` when missing (block 3) |
| `score_case` | the three scores at every cut-off; an empty `CaseScore` for an unanswerable case (block 4) |
| `score_run` | checks cut-offs, cases, split, and pairing; scores every case; builds all 18 slices |
| `_slice` | the plain mean over scored cases; `mean` for exact fractions, `math.fsum` for nDCG |
| `_memberships` | the slice names one case belongs to; no `direction:` for an unanswerable case |

`score_run` works on `checked`, its own tuple copy of the cases, so the cases cannot change between the checks and the scoring. The `cast(Fraction, ...)` in `_slice` only tells the type checker what is already true: a scored case always has a reciprocal rank.

Append to `src/knowledge_service/evaluation_retrieval_metrics.py`, leaving two blank lines after `RetrievalScores`:

```python
def relevant_ranks(case: EvaluationCase, ranking: Ranking) -> tuple[int | None, ...]:
    """Return where each expected reference first appears, counted from 1."""
    _check_case(case)
    first: dict[EvidenceReference, int] = {}
    for position, reference in enumerate(_ranking(case.case_id, ranking), start=1):
        if reference is not None:
            first.setdefault(reference, position)
    return tuple(first.get(reference) for reference in case.expected_evidence)


def score_case(
    case: EvaluationCase, ranking: Ranking, cutoffs: tuple[int, ...] = CUTOFFS
) -> CaseScore:
    """Score one case's ranking at every cut-off."""
    _check_cutoffs(cutoffs)
    ranks = relevant_ranks(case, ranking)
    if not ranks:
        return CaseScore(case.case_id, (), (), None, ())
    return CaseScore(
        case_id=case.case_id,
        ranks=ranks,
        recall=tuple((k, recall_at(ranks, k)) for k in cutoffs),
        reciprocal_rank=reciprocal_rank(ranks),
        ndcg=tuple((k, ndcg_at(ranks, k)) for k in cutoffs),
    )


def score_run(
    cases: Sequence[EvaluationCase],
    rankings: Mapping[str, Ranking],
    cutoffs: tuple[int, ...] = CUTOFFS,
) -> RetrievalScores:
    """Score every case of one split, then every slice."""
    _check_cutoffs(cutoffs)
    checked = _cases(cases)
    split = _one_split(checked)
    _check_pairing(checked, rankings)
    scores = {
        case.case_id: score_case(case, rankings[case.case_id], cutoffs)
        for case in checked
    }
    members = {case.case_id: _memberships(case) for case in checked}
    slices = tuple(
        _slice(
            name,
            [scores[case.case_id] for case in checked if name in members[case.case_id]],
            cutoffs,
        )
        for name in SLICES
    )
    return RetrievalScores(
        split=split,
        cutoffs=cutoffs,
        cases=tuple(scores[case.case_id] for case in checked),
        slices=slices,
    )


def _slice(name: str, scores: list[CaseScore], cutoffs: tuple[int, ...]) -> SliceScore:
    scored = [score for score in scores if score.scored]
    if not scored:
        return SliceScore(name, len(scores), 0, (), None, ())
    recall = tuple(
        (k, mean([dict(score.recall)[k] for score in scored])) for k in cutoffs
    )
    ndcg = tuple(
        (k, math.fsum(dict(score.ndcg)[k] for score in scored) / len(scored))
        for k in cutoffs
    )
    mrr = mean([cast(Fraction, score.reciprocal_rank) for score in scored])
    return SliceScore(name, len(scores), len(scored), recall, mrr, ndcg)


def _memberships(case: EvaluationCase) -> frozenset[str]:
    names = {
        "all",
        f"question:{case.question_language}",
        f"class:{case.query_class}",
        f"difficulty:{case.difficulty}",
        f"kind:{case.kind}",
    }
    # An unanswerable case has no evidence language, so no direction.
    if case.evidence_language is not None:
        names.add(f"direction:{case.direction}")
    return frozenset(names)
```

**Check:** not runnable yet: `score_case` calls `_check_cutoffs` and `_ranking`, which Step 6 adds.

## Step 6 — Check every input before scoring

**Coding step.** You append the input checks, the last part of the module.

**In plain words.** These functions make sure the scorer only works on values that cannot lie: plain lists and tuples, a plain dictionary with plain text keys, and cases whose fields still have the types the dataset loader gave them. Anything else is refused with a clear, typed error that names at most a case ID and a count. Block 6 shows what goes wrong without them.

| Function | Refuses | Error |
|---|---|---|
| `_check_cutoffs` | empty, not a tuple, not increasing, a `bool`, outside 1..1,000 | `InvalidCutoffs` |
| `_is_reference` | a subclass, or a reference whose fields are not exactly `str` | (used by the checks below) |
| `_check_case` | not an `EvaluationCase`, or a field changed after loading | `InvalidCase` |
| `_cases` | not a list or tuple, or empty | `InvalidCase` |
| `_one_split` | cases from both splits | `MixedSplits` |
| `_check_pairing` | not exactly a `dict` with `str` keys, a case twice, a case without ranking, an extra ranking | `RankingMismatch` |
| `_ranking` | not a list or tuple, more than 1,000 items, an item that is not a reference or `None` | `InvalidRanking` |

An extra ranking key came from the caller and could hold anything, so the message counts extra keys instead of repeating them.

Append to `src/knowledge_service/evaluation_retrieval_metrics.py`, leaving two blank lines after `_memberships`:

```python
def _check_cutoffs(cutoffs: tuple[int, ...]) -> None:
    if (
        type(cast(object, cutoffs)) is not tuple
        or not cutoffs
        or any(type(k) is not int or not 1 <= k <= MAX_RANKING for k in cutoffs)
        or list(cutoffs) != sorted(set(cutoffs))
    ):
        raise InvalidCutoffs(
            f"cut-offs must be increasing ints from 1 to {MAX_RANKING}"
        )


def _is_reference(item: object) -> bool:
    # Exact types only: a subclass could lie about its hash or equality.
    return (
        type(item) is EvidenceReference
        and type(item.document) is str
        and type(item.heading) is str
    )


def _check_case(case: EvaluationCase) -> None:
    # The loader checked the case, but a frozen dataclass can still be
    # changed with object.__setattr__; recheck every field scoring reads.
    if type(cast(object, case)) is not EvaluationCase:
        raise InvalidCase("every case must be an EvaluationCase")
    labels = (
        (case.split, Split),
        (case.question_language, Language),
        (case.query_class, QueryClass),
        (case.difficulty, Difficulty),
        (case.kind, CaseKind),
    )
    expected = cast(object, case.expected_evidence)
    if (
        type(cast(object, case.case_id)) is not str
        or any(type(value) is not kind for value, kind in labels)
        or case.question_language not in _LANGUAGES
        or (
            case.evidence_language is not None
            and case.evidence_language not in _LANGUAGES
        )
        or type(expected) is not tuple
        or not all(_is_reference(item) for item in case.expected_evidence)
        or len(set(case.expected_evidence)) != len(case.expected_evidence)
    ):
        raise InvalidCase("a case was changed after the dataset loaded it")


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
    cases: tuple[EvaluationCase, ...], rankings: Mapping[str, Ranking]
) -> None:
    if type(cast(object, rankings)) is not dict or any(
        type(cast(object, key)) is not str for key in rankings
    ):
        raise RankingMismatch("rankings must be a dict keyed by case ID")
    seen: set[str] = set()
    for case in cases:
        if case.case_id in seen:
            raise RankingMismatch(f"case {case.case_id} appears twice")
        seen.add(case.case_id)
        if case.case_id not in rankings:
            raise RankingMismatch(f"case {case.case_id} has no ranking")
    extra = len(rankings) - len(seen)
    if extra:
        # The keys came from the caller, so they are counted, not repeated.
        raise RankingMismatch(f"{extra} rankings name no case of this run")


def _ranking(case_id: str, ranking: Ranking) -> tuple[EvidenceReference | None, ...]:
    # A list or tuple tells the truth about its length and gives the same
    # items every time, so the bound below cannot be dodged.
    if type(cast(object, ranking)) not in (list, tuple):
        raise InvalidRanking(f"case {case_id}: a ranking must be a list or tuple")
    if len(ranking) > MAX_RANKING:
        raise InvalidRanking(
            f"case {case_id}: a ranking holds at most {MAX_RANKING} Chunks"
        )
    items = tuple(ranking)
    if any(item is not None and not _is_reference(item) for item in items):
        raise InvalidRanking(
            f"case {case_id}: a ranking holds references and Nones only"
        )
    return items
```

**Check:** `uv run ruff check src/knowledge_service/evaluation_retrieval_metrics.py` and `uv run pyright src/knowledge_service/evaluation_retrieval_metrics.py` report nothing.

## Step 7 — Test the module

**Coding step.** You write the tests for the new module.

**In plain words.** The tests build small cases in code, hand the scorer rankings you can check by hand, and compare every score with the number you work out on paper. They then check empty cases and slices, refused input, and the hostile inputs from block 6. Two property tests try many random rankings: every score stays between 0 and 1, and repeating a returned Chunk never raises a score.

| Group | Tests |
|---|---|
| one case | the toy ranking of "What you will do"; labels by value; a repeated reference; `None` takes a place; empty ranking scores 0; unanswerable has no score; recall ceiling when k is smaller than the number of relevant Chunks |
| a run and its slices | plain means over scored cases (MRR 2/3); same 18 slices every run; empty slices report nothing; no direction for unanswerable; case order does not matter |
| refused input | both splits; a missing, extra, or doubled ranking; an empty run; malformed and overlong rankings; the 1,000 limit itself; bad cut-offs; non-cases; no heading in any message; rankings that are not a dict |
| properties | scores stay in 0..1; repeating Chunks changes nothing |
| hostile input | each finding of block 6 |

`_case` builds a valid `EvaluationCase`: answerable when you pass references, unanswerable when you pass none. `_changed` uses `object.__setattr__` to do what only a hostile caller could do to a frozen case. `PRIVATE_HEADING` is a marker: a test fails if it ever shows up in an error message.

Create `tests/test_evaluation_retrieval_metrics.py`:

```python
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
    ],
)
def test_a_case_changed_after_loading_is_refused(field: str, value: object) -> None:
    case = _changed(_case("changed", A), field, value)

    with pytest.raises(InvalidCase):
        score_case(case, [A])
    with pytest.raises(InvalidCase):
        score_run([case], {"changed": [A]})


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
```

**Check:** `uv run pytest tests/test_evaluation_retrieval_metrics.py -q` prints `57 passed`.

## Step 8 — Document the metrics

**No coding in this step.** You add one section to the evaluation strategy so the next lessons know what the numbers mean.

In `docs/evaluation.md`, find the paragraph under the Metrics table that starts with "Establish thresholds only after measuring a named baseline." Below it, and above `## Judge policy`, add:

```markdown
### Retrieval metrics

`knowledge_service.evaluation_retrieval_metrics` scores the rankings of one run over one split of a released dataset. The caller hands over, per case ID, the Chunks its search returned in order, each named by Document path and heading path, or None for a Chunk no reference can name. `score_run` returns every case's scores and the same 18 slices on every run: all cases, each question language, each direction, each query class, each difficulty, and each kind.

- A Chunk is relevant when the case's expected evidence names it. Labels are matched by path and heading, never by Chunk ID, so they survive re-ingestion. Every relevant Chunk has gain 1: the dataset holds no grades.
- Recall@k and the reciprocal rank are exact fractions (`retrieval.ranking_metrics`). nDCG@k weighs a Chunk at rank r by 1 / log2(r + 1) and divides by the best order of the case's relevant Chunks within k. With more relevant Chunks than k, Recall@k cannot reach 1, while nDCG@k can.
- A reference returned twice counts at its first position; a None still takes a position.
- An unanswerable case has no retrieval score; it is counted in its slices and left out of their means. A slice with no scored case reports no score, never 0. An answerable case with an empty ranking scores 0.
- A slice is the plain mean over its scored cases; it reports how many cases it holds and how many were scored.
- A run is one split (`MixedSplits`), and every case has exactly one ranking (`RankingMismatch`). Cases and rankings are plain lists or tuples, and each case is checked again before scoring (`InvalidCase`). Rankings hold at most 1,000 Chunks; cut-offs are increasing ints from 1 to 1,000. Errors name case IDs and counts, never text.

Forbidden and hostile evidence do not change these scores; leakage is the security metric's job.
```

**Check:** `make docs-check` passes.

## Step 9 — Run the checks, break the code on purpose, record the evidence

**No coding in this step** (apart from temporary breaks you undo). You prove that the gates pass and that each rule has a test that notices when it breaks.

Run the narrow check, then the gates:

```bash
uv run pytest tests/test_ranking_metrics.py tests/test_evaluation_retrieval_metrics.py -q
make format-check
make lint
make typecheck
make test-unit
make docs-check
git diff --check
git add -N src/knowledge_service/evaluation_retrieval_metrics.py tests/test_evaluation_retrieval_metrics.py
pre-commit run --files src/knowledge_service/retrieval/ranking_metrics.py src/knowledge_service/evaluation_retrieval_metrics.py tests/test_ranking_metrics.py tests/test_evaluation_retrieval_metrics.py docs/evaluation.md
```

Expected: 62 and 57 passed in the narrow check; about 4,600 unit tests passed in `make test-unit` (my run: 4600 passed, 4 skipped). No integration test is needed: nothing here touches PostgreSQL or Redis.

Then make each break below, run the two test files, see the named test fail, and undo the break. Run pytest with `PYTHONDONTWRITEBYTECODE=1` so Python does not reuse a stale compiled file.

| Break | Test that must fail |
|---|---|
| `ranking_metrics.py`: `if len(set(found)) != len(found):` → `if False:` | `test_a_bad_rank_list_is_refused_by_ndcg` (two cases) |
| `ranking_metrics.py`: `range(1, min(k, len(ranks)) + 1)` → `range(1, k + 1)` | 12 tests, among them `test_a_toy_ranking_gives_the_hand_calculated_scores` |
| `first.setdefault(reference, position)` → `first[reference] = position` | `test_a_repeated_reference_counts_at_its_first_position_only` |
| in `_slice`, return `Fraction(0)` and `0.0` scores instead of empty ones when nothing is scored | `test_a_slice_without_scored_cases_has_no_scores_not_zero` |
| in `_one_split`, `if len(splits) != 1:` → `if False:` | `test_cases_from_both_splits_are_refused` |
| in `_check_pairing`, `if extra:` → `if False:` | `test_a_ranking_for_an_unknown_case_is_refused_without_repeating_it` |
| in `_ranking`, `if len(ranking) > MAX_RANKING:` → `if False:` | `test_an_overlong_ranking_is_refused` |
| in `_check_case`, delete the line `or len(set(case.expected_evidence)) != len(case.expected_evidence)` | `test_a_case_changed_after_loading_is_refused[expected_evidence-value0]` |
| in `_ranking`, `if type(cast(object, ranking)) not in (list, tuple):` → `if isinstance(ranking, (str, bytes)):` | `test_a_huge_range_is_refused_before_its_length_is_read` and three more |

Each row was checked while preparing this lesson.

Write the evidence file `docs/evidence/M10-T06-implement-retrieval-metrics.md` with: the invariant, expected failure, and owners from Step 1; your prediction and how it compared; what changed (files and public names); the hand-calculated toy table from "What you will do"; the test counts; the breaks; the gates; and the known limits:

- every relevant Chunk has gain 1, because the dataset records no grades;
- Recall@k cannot reach 1 when a case has more relevant Chunks than k;
- forbidden and hostile evidence do not change these scores; leaks are counted by later lessons;
- nothing calls the scorer yet; M10-T11's runner will, and only then can the released dataset be scored;
- with 3 released cases, most slices are empty, and the ones that are not rest on one or two cases.

No external call was made and nothing was spent.

## Completion checklist

- [ ] `ndcg_at` is in `src/knowledge_service/retrieval/ranking_metrics.py`, and `tests/test_ranking_metrics.py` passes: 62 passed.
- [ ] `src/knowledge_service/evaluation_retrieval_metrics.py` exists; ruff and pyright report nothing.
- [ ] `tests/test_evaluation_retrieval_metrics.py` passes: 57 passed.
- [ ] The toy ranking X, A, Y, B gives the scores in the table at the top, and you can work them out on paper.
- [ ] `docs/evaluation.md` has the "Retrieval metrics" section, and `make docs-check` passes.
- [ ] Every deliberate break was caught by its test.
- [ ] Full gates pass: format, lint, types, unit tests, docs, hooks.
- [ ] The evidence file records the invariant, owners, counts, breaks, and known limits.

When you are done, share your implementation or any error, and I will review it.

## Reflection questions

1. Your scorer reports MRR 0.80 for a run. A week later the runner has a bug and hands over every ranking reversed, best Chunk last. Which of Recall@10, MRR, and nDCG@10 would notice, and which might not change at all?
2. You re-import the corpus, and chunking now splits one long section into two Chunks with the same heading path. The search returns both, at places 1 and 2. What do the scores say for a case that expects that heading, and why is that the fair answer?
3. A teammate says: "Unanswerable cases should score 1 when the search returns nothing, because that is the right behaviour." What would that do to MRR when next month's dataset version adds twenty unanswerable cases, and where should "returns nothing when nothing answers" be measured instead?
4. The overall MRR rises from 0.80 to 0.82 after a change, but `direction:uk->en` falls from 0.60 to 0.45. It holds 4 scored cases. What do you conclude, and what would you want to know before trusting either number?
5. A permission case's ranking contains the Chunk its reader must not see, at place 1. What do these scores say, and which later part of the project has to catch it?
6. What would show this design is wrong? For example: what would you conclude if nDCG@10 kept rising between releases while users found answers no faster, or if most cases had more relevant Chunks than 10?
