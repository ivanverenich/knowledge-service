# M10-T08 — Implement Citation metrics evidence

Completed: 2026-12-11.

## Invariant

For one split of a released dataset and one `CitedAnswer` per case, the
scores depend only on the decisions, the given Evidence, the Citation
positions, and the case labels. The same input always gives exactly equal
fractions. Every score lies between 0 and 1 or is None. Precision is never
above validity. Adding an irrelevant or repeated Citation never raises
precision and never lowers claim support or source coverage.

Expected failure: a caller mistake (a malformed `CitedAnswer`, a position
past the end of `given`, an abstention with Citations, a missing Answer,
cases from both splits, a case changed after loading). Each raises a
subclass of `CitationScoringError` that names only case IDs, positions,
and counts.

Owners: there are no retries, because the scorer is a pure function with
no network, database, or clock; replaying the same input gives the same
scores. Authorization is not enforced here: the runner asks each Question
as the case's reader (M10-T11) and search decides what that reader sees
(M07). The scorer measures access instead: a Citation of forbidden
evidence is invalid and counted. No cost or latency: nothing is called.

## Prediction

Three cases: 1 (answerable) cites A, B, C; 2 (answerable) answers with no
Citations; 3 (unanswerable) abstains. Prediction for slice `all`:
`citations` 3, `uncited_answers` 1, validity scored 1 and not applicable
2, claim support mean 1/2 (case 1 scores 1, case 2 scores 0, case 3 does
not apply). `test_a_run_reports_every_slice_in_order` asserts exactly
these values and passes. Precision mean is 1 (case 1 only), source
coverage mean 1/2.

An Answer with no Citations gets None for precision because 0/0 is not a
share of anything; it gets 0 for claim support because no expected claim
is backed, and None there would let uncited Answers vanish from the mean.

## What changed

- `src/knowledge_service/evaluation_citation_metrics.py` (new):
  `MAX_CITATIONS`; `CitationScoringError`, `InvalidCitedAnswer`,
  `InvalidCase`, `CitedAnswerMismatch`, `MixedSplits`; `CitedAnswer`,
  `CitationScore`, `MetricSummary`, `CitationSliceSummary`,
  `CitationScores`; `score_citation`, `score_citations`.
- `tests/test_evaluation_citation_metrics.py` (new): 54 tests.
- `docs/evaluation.md`: new section "Citation metrics" after "Answer
  metrics".

All code and the docs section were extracted from the lesson's code
blocks by a script, so the bytes match the lesson. No departures.

One fix outside the lesson, to an older M09 bug the full unit run exposed
(see "Older M09 bug fixed"):

- `src/knowledge_service/compatibility/citations.py`: new `_LIST_MARKER`
  and `_not_a_list_marker`; the module docstring names the one escaped `)`.
- `tests/test_compatible_citations.py`: new
  `test_a_title_like_a_list_marker_stays_one_item` (6 cases), two more
  titles in `test_a_title_is_shown_exactly_and_never_runs`, and a
  `math_closer` helper that allows exactly that one escaped `)`
  (58 → 66 tests).

## Synthetic Answers

Given Evidence `(A, B, C, X, F, H, None)`; the case expects A, B
(`public/leave.md`) and C (`public/payroll.md`); claim 0 rests on A,
claim 1 on B and C.

| The Answer cites | Validity | Precision | Claim support | Source coverage |
|---|---|---|---|---|
| A, B, C (strong) | 1 | 1 | 1 | 1 |
| nothing (missing) | None | None | 0 | 0 |
| A, B, C, X, H, the unnamed Chunk (excess) | 1 | 1/2 | 1 | 1 |
| X only (wrong) | 1 | 0 | 0 | 1/2 |
| A, plus an ID it was never given (invalid) | 1/2 | 1/2 | 1/2 | 1/2 |

The first five tests assert these exact fractions and pass.

## Test counts

- `tests/test_evaluation_citation_metrics.py`: 54 passed.
- `tests/test_compatible_citations.py`: 66 passed (58 before).
- `make test-unit`: 4736 passed, 1004 deselected.

## Deliberate breakages

Each was applied by a script, the test file was run with
`PYTHONDONTWRITEBYTECODE=1`, and the file was restored.

| Breakage | Failing tests |
|---|---|
| `_claim_support`: `if all(` → `if any(` | 1: `test_a_claim_needs_every_chunk_it_lists` |
| `score_citation`: precision counts every relevant copy | 1: `test_a_repeated_citation_counts_but_finds_nothing_new` |
| `score_citation`: forbidden skip deleted | 3: `test_a_forbidden_citation_is_invalid_counted_and_supports_nothing`, `test_an_answer_to_an_unanswerable_case_has_validity_only`, `test_slice_counts_add_security_facts` |
| `score_citation`: abstention check → `if False:` | 2: `test_an_abstention_with_citations_is_refused`, `test_errors_never_repeat_a_path_or_heading` |
| `_cited`: `type(position) is not int` → `not isinstance(position, int)` | 1: the `True` case of `test_a_malformed_answer_is_refused` |
| `_is_reference`: `try`/`except` removed | 2: both cases of `test_a_given_reference_with_a_deleted_field_is_refused` |
| `_intact`: `MAX_CLAIMS` check deleted | 1: the claims case of `test_a_case_past_the_loader_limits_is_refused` |
| `_intact`: `MAX_REFERENCES` check deleted | 1: the forbidden case of `test_a_case_past_the_loader_limits_is_refused` |
| `_intact`: two-labels check deleted | 3: all cases of `test_a_chunk_with_two_labels_is_refused` |
| `_intact`: repeated-position check deleted | 1: `test_a_claim_listing_a_position_twice_is_refused` |

10 of 10 breakages were caught by the tests the lesson names.

For the M09 fix, `label = _not_a_list_marker(_plain(named))` → `label =
_plain(named)` failed 5 cases: `test_a_title_like_a_list_marker_stays_one_item`
(`0)`, `1) Intro (draft)`, nine digits) and the two new titles of
`test_a_title_is_shown_exactly_and_never_runs`; restored, 66 passed.

## Older M09 bug fixed

The first full unit run failed one older test,
`test_only_a_checked_link_is_ever_clickable`. Hypothesis generated the
source title `0)`: the Sources section wrote `1. 0)`, and Markdown read the
second `0)` as a new ordered list inside the first, so `1) Intro` showed
as a nested item "Intro". It failed the same way with this lesson's
changes stashed. `citations.py` escapes every punctuation mark except `)`
and `]`, because Open WebUI reads `\)` as the end of math (M09-T08);
`1.` was safe, `1)` was not.

Fix: escape the `)` only when up to nine ASCII digits and `)` start an
unlinked line and a space or the end follows, the exact form of a list
marker. Open WebUI v0.13.5's `katex-extension.ts` (read from the
running container's source map) starts inline math only at `\(` and
closes it at a later `\)` in the same item. Only digits come before this
`\)`, so it cannot close math; a `\(` after it finds no closer. Not
checked in the browser.

## Checks

`make format-check` (429 files formatted), `make lint`, `make typecheck`
(0 errors), `make test-unit` (4736 passed), `make docs-check`, and
`git diff --check` pass. `pre-commit run --files` on every changed file
(new files staged with `git add -N` first) passes every hook.

No integration test was needed: nothing here touches PostgreSQL or Redis.

## Completion review

The lesson's code and docs section are byte copies of the lesson, so the
Standards and Spec reviewer subagents were skipped by the verbatim rule;
mechanical checks only. The M09 fix is small, test-first by a failing
Hypothesis example, and has its own deliberate break. Every checklist
item holds: the module clean under ruff and pyright, 54 tests pass, the
five-row table reproduced, "Citation metrics" in `docs/evaluation.md`,
all 10 breakages caught, all gates and hooks pass.

## Security and privacy

Pure functions over in-memory values: no database, network, model, or
private corpus text. Error messages name only case IDs, positions, and
counts; a test plants a private path and heading and fails if either
appears in a message. Citations of forbidden and hostile evidence are
counted per case and per slice, so M10-T13 can require the forbidden
count to be zero.

## Known limits

- Validity checks where a Citation points, not what the Answer says
  about it; a Citation of the right Chunk next to a wrong number is caught
  by M06's support check and M10-T07's faithfulness, not here.
- Claim support reads "every listed Chunk" and source coverage counts
  whole Documents; if reviewers start listing alternative Chunks for one
  claim, support will under-score, and the dataset would need a way to
  say "any of these".
- Claim support uses the case's expected claims, not the sentences the
  Answer actually wrote; an Answer that cites A, B, C but states only
  claim 0 still scores full support, and M10-T07's completeness shows the
  gap.
- A Chunk with no reference can be cited validly but never counts as
  expected.
- Nothing calls the scorer yet; M10-T11's runner must turn each
  Citation's Evidence ID into a position in the given Evidence.
- With few released cases, most slices are empty, and the ones that are
  not rest on one or two cases.

No external call was made and nothing was spent.

## Reflection (draft for the learner to rewrite)

1. Citing everything: claim support and source coverage go up or stay at
   1, precision goes down, validity stays the same (every given Chunk the
   reader may see is valid). The precision drop next to unchanged support
   makes the change visible as decoration, not improvement.
2. A Citation says only which Chunk is behind the Answer, not that the
   sentence next to it is true to that Chunk: the Answer can cite A and
   still state the wrong number of days.
3. Validity drops: the unknown ID arrives as position None and counts as
   invalid. A scorer that trusted every Citation would have dropped it or
   treated it as real, and the regression would have stayed hidden or
   even raised precision.
4. `hostile` goes up by one per Citation of the notice, and `citations`
   grows; precision, support, and coverage do not apply. Validity is 1
   because H really was given and the reader may see it: the Citation is
   real, which is exactly why the hostile count is needed to show it.
5. With half the Answers uncited, precision 0 for them would halve the
   precision mean, so it would measure "how often did it cite" instead of
   "how good were the Citations". `uncited_answers`, together with claim
   support and coverage at 0, already shows those Answers.
6. If reviewers often listed two Chunks for a claim where either one
   alone backs it, claim support would under-score correct Answers and
   the "all of these" reading would be wrong. If most Answers cited the
   right Document but the wrong section, coverage would stay high while
   support stays low, and coverage would be the wrong headline number.
