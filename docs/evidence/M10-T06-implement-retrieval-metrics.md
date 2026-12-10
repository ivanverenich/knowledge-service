# M10-T06 — Implement retrieval metrics evidence

Completed: 2026-12-10.

## Invariant

For one split of a released dataset and one ranking per case, the scores
depend only on the positions of the expected references: the same
rankings always give the same numbers, every score lies between 0 and 1,
and every report has the same 18 slices in the same order. Expected
failure: a caller mistake (a missing ranking, cases from both splits, a
ranking that is not a list or tuple); each raises a subclass of
`RetrievalScoringError` that names only case IDs and counts. Owners: there
are no retries, because the scorer is a pure function with no network,
database, or clock; a refused call changes nothing and is called again
with fixed input. Authorization is not enforced here: search (M07) and the
runner (M10-T11, searching as each case's reader) own it, and leakage is
counted by the security metric (M10-T08, M10-T13).

## Prediction

For relevant A and B and the ranking B, X, A (A at 3, B at 1), the
prediction was Recall@1 = 1/2, Recall@3 = 1, reciprocal rank = 1,
nDCG@3 = (1 + 0.5) / (1 + 0.6309) = 0.9197. The implemented code gives
exactly these: `1/2`, `1`, `1`, `0.9197`. Why an unanswerable case is left
out of means rather than scored 0: recall there is 0 / 0, and a 0 (or 1)
would move the MRR whenever the dataset gains or loses unanswerable cases,
without search changing.

## What changed

- `src/knowledge_service/retrieval/ranking_metrics.py`: new `ndcg_at`,
  private `_weight` and `_check_cutoff` (now shared with `recall_at`);
  docstring describes nDCG and why it is a float.
- `src/knowledge_service/evaluation_retrieval_metrics.py` (new):
  `CUTOFFS`, `MAX_RANKING`, `SLICES`, `Ranking`; `RetrievalScoringError`,
  `InvalidRanking`, `InvalidCutoffs`, `InvalidCase`, `RankingMismatch`,
  `MixedSplits`; `CaseScore`, `SliceScore`, `RetrievalScores`;
  `relevant_ranks`, `score_case`, `score_run`.
- `tests/test_ranking_metrics.py`: nDCG tests added (62 tests in all).
- `tests/test_evaluation_retrieval_metrics.py` (new): 57 tests.
- `docs/evaluation.md`: new section "Retrieval metrics".

All code and the docs section were extracted from the lesson's code
blocks by a script, so the bytes match the lesson. No departures.

## Hand-calculated toy ranking

Relevant A and B; search returns X, A, Y, B (A at 2, B at 4). Output of
the implemented functions:

| Score | Value | Why |
|---|---|---|
| Recall@1 | 0 | nothing relevant in the top 1 |
| Recall@3 | 1/2 | A in the top 3, B not |
| Recall@5 | 1 | both in the top 5 |
| Reciprocal rank | 1/2 | first relevant Chunk at rank 2 |
| nDCG@3 | 0.3869 | 0.6309 / (1 + 0.6309) |
| nDCG@5 | 0.6509 | (0.6309 + 0.4307) / (1 + 0.6309) |

## Test counts

- `tests/test_ranking_metrics.py`: 62 passed.
- `tests/test_evaluation_retrieval_metrics.py`: 57 passed.
- `make test-unit`: 4604 passed, 1004 deselected.

## Deliberate breakages

Each was applied by a script, both test files were run with
`PYTHONDONTWRITEBYTECODE=1`, and the file was restored.

| Breakage | Failing tests |
|---|---|
| `ranking_metrics.py`: `if len(set(found)) != len(found):` → `if False:` | 2: `test_a_bad_rank_list_is_refused_by_ndcg[ranks8]`, `[ranks9]` |
| `ranking_metrics.py`: `range(1, min(k, len(ranks)) + 1)` → `range(1, k + 1)` | 12, including `test_a_toy_ranking_gives_the_hand_calculated_scores` |
| `first.setdefault(reference, position)` → `first[reference] = position` | 2: `test_a_repeated_reference_counts_at_its_first_position_only`, `test_repeating_a_returned_chunk_never_raises_a_score` |
| `_slice` returns `Fraction(0)` / `0.0` scores when nothing is scored | 1: `test_a_slice_without_scored_cases_has_no_scores_not_zero` |
| `_one_split`: `if len(splits) != 1:` → `if False:` | 1: `test_cases_from_both_splits_are_refused` |
| `_check_pairing`: `if extra:` → `if False:` | 1: `test_a_ranking_for_an_unknown_case_is_refused_without_repeating_it` |
| `_ranking`: `if len(ranking) > MAX_RANKING:` → `if False:` | 1: `test_an_overlong_ranking_is_refused` |
| `_check_case`: duplicate-evidence line deleted | 1: `test_a_case_changed_after_loading_is_refused[expected_evidence-value0]` |
| `_ranking`: exact list/tuple check → `isinstance(ranking, (str, bytes))` | 4: `test_a_huge_range_is_refused_before_its_length_is_read`, `test_a_list_subclass_cannot_lie_about_its_length`, `test_a_malformed_ranking_is_refused[5]`, `[None]` |

The ranking-metrics docstring example (`ndcg_at((2, 4), 5)`) gives 0.6509.

## Checks

`make format-check`, `make lint`, `make typecheck` (0 errors),
`make test-unit`, `make docs-check`, `git diff --check`, and
`pre-commit run --files` on the five changed files all pass.

## Completion review

The code and docs section are byte copies of the lesson, so the Standards
and Spec reviewer subagents were skipped by the verbatim rule; mechanical
checks only. Every checklist item holds: `ndcg_at` in place, 62 and 57
tests pass, ruff and pyright clean, the toy ranking gives the table above,
"Retrieval metrics" in `docs/evaluation.md`, all 9 breakages caught, all
gates and hooks pass.

## Security and privacy

Pure functions over in-memory values: no database, network, model, or
private corpus text. Error messages name only case IDs and counts; a test
plants a private heading and fails if it ever appears in a message.

## Known limits

- Every relevant Chunk has gain 1, because the dataset records no grades.
- Recall@k cannot reach 1 when a case has more relevant Chunks than k.
- Forbidden and hostile evidence do not change these scores; later lessons
  count leakage.
- Nothing calls the scorer yet; the runner from M10-T11 will, and only then
  can the released dataset be scored.
- With 3 released cases (dev 1, test 2), most slices are empty and the
  non-empty ones rest on one or two cases.

No external call was made and nothing was spent.

## Reflection (draft for the learner to rewrite)

1. Reversed rankings: MRR and nDCG@10 drop sharply (the best Chunk falls
   to the bottom); Recall@10 may not change at all when the ranking has
   10 or fewer Chunks, because it ignores order inside the top k.
2. Both Chunks share one `EvidenceReference`, so the reference counts once,
   at rank 1: Recall 1, reciprocal rank 1, nDCG 1. Honest, because the
   label cannot tell the halves apart and the expected section was found
   first; the copy at rank 2 just takes a place.
3. Scoring unanswerable cases 1 would pull the MRR up by twenty free 1s,
   a gain from the dataset, not from search. "Returns nothing when nothing
   answers" belongs to abstention (M10-T07), measured on the Answer.
4. The overall gain is small and the `uk->en` drop rests on 4 cases (one
   case moving one rank can shift it by 0.1+). Before trusting either:
   the per-case rank changes, the same split and dataset version on both
   runs, and a larger slice.
5. These scores see nothing wrong: they read only expected references. The
   leak is caught by the security metric (M10-T08) and the release gate's
   zero-leak threshold (M10-T13).
6. Rising nDCG@10 without users finding answers faster would mean the cases
   do not represent real Questions or `test` leaked into tuning; most cases
   having more than 10 relevant Chunks would make Recall@10 meaningless and
   call for larger cut-offs or graded labels.
