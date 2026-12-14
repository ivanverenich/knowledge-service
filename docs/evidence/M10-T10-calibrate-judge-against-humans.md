# M10-T10 — Calibrate judge against humans evidence

Completed: 2026-12-14.

## Invariant

Every calibration number compares two grades given to the same text under
the same rubric, and every ungraded unit is counted as skipped, never as a
value.

Expected failure: a grade given to other text or under another rubric
raises `StaleRating`; grades that do not pair with the picked items raise
`CalibrationMismatch`; a broken or hostile ratings file or object raises
`InvalidRatings`; an existing ratings file raises `SheetExists`. Every error
names case IDs, item keys, rater names, or counts, never text.

Owners: there are no retries, because the module calls nothing; a failed
write leaves no files and a rerun is the retry. Authorization is not
enforced here: the organiser gives each rater only their own two files and
keeps the item-key secret; files are created with mode 0600.

## Scope decided on 2026-12-13

On that date only 3 released cases existed (`public-corpus-cases-v1`), no
system Answers (the runner is M10-T11), no live judge run, and no second
bilingual reviewer. The learner chose to build and prove the calibration
tooling on test data now; the learner is reviewer one; the second
reviewer's ratings are deferred; the real calibration uses the private
Confluence corpus.

## What changed

- `src/knowledge_service/evaluation_calibration.py` (new): `pick_items`
  (seeded, takes turns over question language, evidence language, and
  answerability; 30 to 50 items), `item_key` (HMAC with the organiser's
  secret, per rater), `write_sheet` (blinded Markdown sheet plus an all-`todo`
  ratings file, mode 0600, never overwrites ratings), `load_ratings` (strict
  rubric words, field-only errors), `calibrate` (binding by `shown_sha256`,
  claim count, rubric version and fingerprint; raw agreement, Cohen's kappa,
  signed mean difference per pair, dimension, and slice), `report` (numbers
  and case IDs only).
- `tests/test_evaluation_calibration.py` (new): 67 tests, including a
  Hypothesis property test and the adversarial review's regressions.
- `docs/evaluation.md`: new "Judge calibration" section; the two sentences
  that said calibration was not built now point to it.

Both code files were copied verbatim from the lesson's code blocks by a
script and are byte-identical to them (checked with `cmp` against a fresh
extraction). They were scanned for invisible Unicode characters: none.

## Tests

`uv run pytest tests/test_evaluation_calibration.py -q`: `67 passed`.

## Deliberate breaks

Run one at a time with `PYTHONDONTWRITEBYTECODE=1`, each restored from an
in-memory copy; after all breaks the file was unchanged and the module's
tests passed again (67 passed).

| Change in `evaluation_calibration.py` | Test that failed | Result |
|---|---|---|
| `partials[1].replace(sheet)` → `sheet.write_text(...)` | `test_a_planted_link_never_redirects_a_write` | caught |
| `os.link(...)` → `partials[0].replace(ratings)` | `test_a_sheet_never_overwrites_ratings` | caught |
| binding check without `rated.shown_sha256 != item.shown_sha256 or` | `test_a_rating_for_other_shown_text_is_stale` (4 cases) | caught |
| `hmac.new(secret, message, hashlib.sha256)` → `hashlib.sha256(message)` | `test_an_item_key_needs_the_secret_and_differs_per_rater` | caught |
| no `type(rated) is not RatedItem` check | `test_hostile_ratings_raise_typed_errors` | caught |
| no `type(shown) is not str or` | `test_hostile_ratings_raise_typed_errors` | caught |
| no `type(judged_answer) is not str or` | `test_a_hostile_judge_run_or_input_raises_typed_errors` | caught |
| no `isinstance(path, Path)` check in `load_ratings` | `test_a_hostile_judge_run_or_input_raises_typed_errors` | caught |
| `text.split("\n")` → `text.splitlines()` in `_fenced` | `test_a_sheet_keeps_every_line_as_the_judge_read_it` | caught |
| no `object_pairs_hook=_unique_keys` | `test_load_refuses_a_repeated_key_and_accepts_a_byte_order_mark` | caught |
| `"utf-8-sig"` → `"utf-8"` | `test_load_refuses_a_repeated_key_and_accepts_a_byte_order_mark` | caught |
| `kappa = observed` | `test_a_judge_that_always_says_full_agrees_often_but_kappa_is_zero` | caught |
| skipped unit counted as `(a or 0, b or 0)` | `test_unrated_and_missing_units_are_skipped_and_counted` | caught |
| `_fenced(item.case.case_id + item.case.question)` | `test_a_sheet_is_blinded_private_and_all_todo` | caught |
| ratings file not removed when the sheet fails | `test_a_failed_sheet_leaves_no_ratings_file` | caught |
| pairs unpacked outside the `try` | `test_a_proxy_over_bad_pairs_raises_a_typed_error` | caught |
| case ID check → `if False:` | `test_a_case_changed_after_loading_raises_a_typed_error` (2 cases) | caught |
| question-language label check → `False` | `test_a_case_changed_after_loading_raises_a_typed_error` | caught |

All 18 breaks caught.

## Report on test data

30 test Answers; reviewer one gives `partial` correctness to ten, the judge
says `full` to all (the lesson's block 5 example):

```text
| reviewer-one | judge | correctness | all | 30 | 0 | 0.667 | 0.000 | 0.333 |
```

Raw agreement 0.667, kappa 0, the judge one third of a level more lenient,
as computed by hand in the lesson.

## Gates

| Command | Result |
|---|---|
| `make format-check` | 435 files already formatted |
| `make lint` | All checks passed |
| `make typecheck` | 0 errors, 0 warnings, 0 informations |
| `make test-unit` | 4907 passed, 1004 deselected |
| `make docs-check` | passed |
| `git diff --check` | clean |
| `make hooks` (new files staged with `git add -N`) | all hooks passed, gitleaks included |

No integration slice applies: the module calls no database, network, or
model. External spend: none.

## Review

The Standards and Spec subagent reviewers were skipped: the code is the
lesson's code, copied verbatim, and the lesson was reviewed adversarially
when it was written. The mechanical checks above (tests, gates, 18
deliberate breaks, byte comparison with the lesson) stand in for them.

## Privacy

No sheet, ratings file, or real calibration was produced. This file holds
numbers, test-data case IDs, and code names only; no Question, Answer,
claim, or Evidence text from any corpus.

## Deferred

Deferred: the real calibration needs Answers from M10-T11 and a second bilingual
reviewer. After M10-T11: pick 30-50 Answers from the private Confluence run with
pick_items, write one sheet per rater into datasets/private/calibration/ with a
secret kept outside that folder, collect both raters' files, run calibrate, and
commit only the report's numbers and case IDs. Record there: every disagreement
read and explained, any rubric change (new RUBRIC_VERSION, ratings redone), and
the remaining bias (language slices, reviewer one knew the cases from M10-T05).

## What would falsify the design

Two people disagree with each other about as much as each disagrees with
the judge: then the rubric, not the judge, is the problem, and the rubric's
words change first (new `RUBRIC_VERSION`, all ratings redone). A kappa that
swings widely between two seeds of `pick_items` would show 30 to 50 Answers
are too few for a finding.

## Reflection (draft for the learner to rewrite)

1. A grade made on Monday for an Answer that changed on Tuesday no longer
   matches `shown_sha256`, so `calibrate` raises `StaleRating` instead of
   comparing it with a judgment about different text.
2. A judge that says `full` to everything agrees often when most Answers
   are good, but its kappa is 0: it distinguishes nothing. Raw agreement
   alone rewards it.
3. Fifteen `todo` grades appear as skipped units in Progress and in each
   pair's `Skipped` column; counting them as `none` would invent
   disagreements and make the judge look lenient.
4. A plain hash of the case ID can be rebuilt by anyone with the dataset,
   which names every item; the HMAC needs the organiser's secret.
5. Reviewer one checked these cases in M10-T05 and may recognise them; the
   report's evidence records this as remaining bias.
6. See "What would falsify the design" above.
