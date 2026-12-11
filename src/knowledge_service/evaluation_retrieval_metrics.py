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
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import cast

from knowledge_service.evaluation_datasets import (
    MAX_NAME_CHARACTERS,
    Answerability,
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

_CASE_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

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
    members = {case.case_id: slice_names(case) for case in checked}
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


def slice_names(case: EvaluationCase) -> frozenset[str]:
    """The names in `SLICES` of every slice the case belongs to."""
    _check_case(case)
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
    try:
        intact = _intact(case)
    except AttributeError:
        # object.__delattr__ can empty a field of a slotted dataclass.
        intact = False
    if not intact:
        raise InvalidCase("a case was changed after the dataset loaded it")


def _intact(case: EvaluationCase) -> bool:
    labels = (
        (case.split, Split),
        (case.question_language, Language),
        (case.query_class, QueryClass),
        (case.difficulty, Difficulty),
        (case.kind, CaseKind),
        (case.answerability, Answerability),
    )
    case_id = cast(object, case.case_id)
    found = cast(object, case.evidence_language)
    expected = cast(object, case.expected_evidence)
    answerable = case.answerability is Answerability.ANSWERABLE
    return (
        # The loader's rule for a case ID, so a message never repeats text.
        type(case_id) is str
        and len(case_id) <= MAX_NAME_CHARACTERS
        and _CASE_ID.fullmatch(case_id) is not None
        and all(type(value) is kind for value, kind in labels)
        and case.question_language in _LANGUAGES
        and (found is None or (type(found) is Language and found in _LANGUAGES))
        and type(expected) is tuple
        and all(_is_reference(item) for item in case.expected_evidence)
        and len(set(case.expected_evidence)) == len(case.expected_evidence)
        # An answerable case has evidence and its language; another, neither.
        and answerable == (found is not None) == bool(case.expected_evidence)
    )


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
