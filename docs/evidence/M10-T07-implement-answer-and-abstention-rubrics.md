# M10-T07 — Implement Answer and abstention rubrics evidence

Completed: 2026-12-11.

## Invariant

For one split of a released dataset, one judgment per case, and rubric
version `answer-rubric/1`, the scores depend only on the decisions, the
levels, and the case labels. The same input always gives exactly equal
fractions, every score lies between 0 and 1, a missing level never enters
a `mean` and always enters the `floor` and the `missing` count, and
abstention is never taken from a judge: it follows from the decision and
the case's answerability. Expected failure: a caller mistake (a judgment
that does not fit its case, another rubric version, a missing judgment,
cases from both splits, a case changed after loading); each raises a
subclass of `AnswerScoringError` that names only case IDs and counts.
Owners: there are no retries, because the scorer is a pure function with
no network, database, or clock. Retrying a failed judge call belongs to
the judge adapter (M10-T09), which hands over `Missing.JUDGE_FAILED`; a
run stopped by its budget hands over `Missing.NOT_JUDGED` (M10-T11).
Authorization is not enforced here: the runner asks as each case's reader
(M10-T11) and search enforces visibility (M07); leaks are counted by the
citation and security metrics (M10-T08, M10-T13). Cost and latency of the
judge are recorded by M10-T09 and M10-T12.

## Prediction

Four answerable cases: 1 answered, correctness full; 2 answered,
correctness missing; 3 answered, correctness none; 4 abstained. Prediction
(the lesson's answer): correctness mean 1/2, floor 1/3, judged 2,
missing 1, not applicable 1, over-abstention rate 1/4. The implemented
code gives exactly `DimensionSummary(judged=2, missing=1,
not_applicable=1, mean=1/2, floor=1/3)` and over-abstention rate `1/4`.
Case 4 is not applicable rather than missing because an abstention has no
text to judge: no level was ever owed, so nothing is absent.

The leave example from the lesson (correctness none, one of two claims
covered, faithfulness full) scores `correctness=0, completeness=1/2,
faithfulness=1`, outcome `correct_answer`: faithful and wrong at once.

## What changed

- `src/knowledge_service/evaluation_retrieval_metrics.py`: `_memberships`
  became public `slice_names` and checks the case first; `_check_case`
  split into `_check_case` and `_intact`; new `_CASE_ID` pattern. A
  changed case is now refused when its ID breaks the loader's rule, its
  `evidence_language` is not exactly a `Language`, answerability,
  evidence, and language disagree, or a field was deleted.
- `src/knowledge_service/evaluation_answer_rubrics.py` (new):
  `RUBRIC_VERSION`, `RUBRIC` (read-only `MappingProxyType`),
  `RUBRIC_SHA256`, `Level`, `Missing`, `Judged`, `Coverage`, `Score`;
  `AnswerScoringError`, `InvalidJudgment`, `InvalidCase`,
  `JudgmentMismatch`, `MixedSplits`; `AnswerJudgment`, `AnswerScore`,
  `DimensionSummary`, `AbstentionSummary`, `SliceSummary`,
  `AnswerScores`; `score_answer`, `score_answers`.
- `tests/test_evaluation_retrieval_metrics.py`: 8 new regression tests
  (65 in all).
- `tests/test_evaluation_answer_rubrics.py` (new): 62 tests.
- `docs/evaluation.md`: new section "Answer metrics".

All code and the docs section were extracted from the lesson's code
blocks by a script, so the bytes match the lesson. No departures.
`RUBRIC_SHA256` is
`a64888499e73c0e25f5246c693b847a9372fd7d1479f2e3708b29617dc722ebe`, as
the lesson states.

## Hand-rated run

| Case | Decision | Correctness | Completeness | Faithfulness | Outcome |
|---|---|---|---|---|---|
| r1 | answer | full = 1 | 2 of 2 = 1 | full = 1 | correct answer |
| r2 | answer | partial = 1/2 | 1 of 2 = 1/2 | none = 0 | correct answer |
| r3 | answer | judge failed | judge failed | full = 1 | correct answer |
| r4 | abstain | does not apply | does not apply | does not apply | over-abstention |
| r5 (unanswerable) | answer | does not apply | does not apply | partial = 1/2 | unsupported answer |

Correctness: mean 3/4, floor 1/2 (judged 2, missing 1, not applicable 2).
Completeness: mean 3/4, floor 1/2. Faithfulness: mean and floor 5/8
(judged 4). Over-abstention rate 1/4, unsupported-answer rate 1. The tests
assert these exact fractions.

## Test counts

- `tests/test_evaluation_answer_rubrics.py`: 62 passed.
- `tests/test_evaluation_retrieval_metrics.py`: 65 passed (57 before).
- Narrow run of both files: 127 passed.
- `make test-unit`: 4674 passed, 1004 deselected.

## Deliberate breakages

Each was applied by a script, both test files were run with
`PYTHONDONTWRITEBYTECODE=1`, and the file was restored.

| Breakage | Failing tests |
|---|---|
| `_summary`: floor over judged only | 3: `test_mean_leaves_missing_out_and_floor_counts_it_as_zero`, `test_completeness_and_faithfulness_over_the_run`, `test_a_slice_with_only_missing_has_no_mean_and_a_zero_floor` |
| `score_answer`: `if not needed and value is not None:` → `if False:` | 4 cases of `test_a_judgment_that_does_not_fit_is_refused` |
| `_coverage_score`: length check deleted | 2 cases of `test_a_judgment_that_does_not_fit_is_refused` |
| `_check_judgment`: `or version != RUBRIC_VERSION` → `or False` | 1 case of `test_a_judgment_that_does_not_fit_is_refused` |
| `RUBRIC`: "a detail is wrong." → "a detail is off." | 1: `test_the_rubric_is_pinned_by_version_and_hash` |
| `RUBRIC`: every `MappingProxyType(` → `dict(` | 1: `test_the_rubric_cannot_be_changed_at_run_time` |
| `_check_judgment`: `except AttributeError:` → `except KeyError:` | 4 cases of `test_a_judgment_with_a_deleted_field_is_refused` |
| `_check_case`: `except AttributeError, RetrievalScoringError:` → `except KeyError:` | 7: `test_a_case_with_a_deleted_field_is_refused` (3), `test_a_changed_case_is_refused`, `test_a_changed_case_is_refused_by_the_run_without_its_text` (3) |
| `_check_case`: `or answerable != bool(case.claims)` deleted | 1: `test_a_changed_case_is_refused` |
| retrieval `_intact`: exact `Language` check → `found in _LANGUAGES` | 2: `test_an_evidence_language_that_lies_is_refused`, one case of `test_a_changed_case_is_refused_by_the_run_without_its_text` |
| retrieval `_intact`: answerability/evidence/language agreement deleted | 3 cases across both files |
| retrieval `_intact`: `_CASE_ID.fullmatch` line deleted | 2: the `case_id` cases in both files |
| retrieval `_check_case`: `except AttributeError:` → `except KeyError:` | 4 cases of retrieval `test_a_case_with_a_deleted_field_is_refused` |

13 of 13 breakages were caught by the tests the lesson names.

## Checks

`make format-check` (427 files formatted), `make lint`, `make typecheck`
(0 errors), `make test-unit`, `make docs-check`, `git diff --check`, and
`pre-commit run --files` on the five changed files (new files staged with
`git add -N` first) all pass. No integration test was needed: nothing
here touches PostgreSQL or Redis.

## Completion review

The code and docs section are byte copies of the lesson, so the Standards
and Spec reviewer subagents were skipped by the verbatim rule; mechanical
checks only. Every checklist item holds: `slice_names` public and the case
check stricter (65 passed), the new module clean under ruff and pyright,
62 tests pass, the `RUN` table reproduced, "Answer metrics" in
`docs/evaluation.md`, all 13 breakages caught, all gates and hooks pass.

## Security and privacy

Pure functions over in-memory values: no database, network, model, or
private corpus text. Error messages name only case IDs and counts; tests
plant a private claim and a private heading and fail if either appears in
a message, including through a changed case ID or a lying language object.

## Known limits

- A judgment does not say which Answer text it judged; M10-T09's raw
  judge artifacts must bind each judgment to the Answer's SHA-256, as
  M06's support report does.
- Three levels are coarse, and nobody has yet measured whether two people
  give the same level; M10-T10 measures that.
- Every expected claim weighs the same in completeness.
- Abstention scores the decision only, not whether the reason given was
  the right one.
- Nothing calls the scorer yet; M10-T09 and M10-T11 will, and only then
  can a real run be scored.
- With few released cases, most slices are empty, and the ones that are
  not rest on one or two cases.

No external call was made and nothing was spent.

## Reflection (draft for the learner to rewrite)

1. Judge times out on every Ukrainian case: `question:uk` shows judged 0,
   missing n, mean None, floor 0. Dropping missing cases would have shown
   no Ukrainian row problem at all, and the `all` mean would silently
   describe English only.
2. Answering an unanswerable case adds one unsupported answer and raises
   the unsupported-answer rate; only faithfulness is judged. Correctness
   is not judged because there are no expected claims to compare with;
   the mistake is already counted by the outcome.
3. The pinned `RUBRIC_SHA256` test fails. Without it, a stricter
   "partial" would move scores with no system change, and last month's
   and this month's means would measure different rules.
4. Not clearly better: one answerable user in eight now gets no answer,
   while no invented answers remain. It depends on how many real
   Questions are unanswerable and how costly a confident wrong answer is
   compared with a refusal for these users.
5. The corpus and retrieval first: the model faithfully repeated its
   Evidence, so the Evidence was outdated or the wrong page was found
   (for example the stale "Видалити…" copies).
6. The scorer cannot tell whether a judgment rated the Answer from this
   run: a judgment reused from an older run, or attached to the wrong
   case's Answer, would score cleanly. Binding to the Answer's SHA-256
   (M10-T09) closes that.
7. Frequent none/full disagreement between careful reviewers would mean
   the level words do not define the levels (M10-T10 measures it); almost
   every case having one expected claim would make completeness a
   duplicate of correctness and not worth a separate column.
