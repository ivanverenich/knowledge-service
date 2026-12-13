# M10-T09 — Implement a versioned judge adapter evidence

Completed: 2026-12-12.

## Invariant

For one run file, every request is judged by one judge identity, one
prompt fingerprint, and one rubric fingerprint, about one exact Answer
(bound by its SHA-256). The spend recorded in the file is never below what
was really spent, and a run never starts an attempt that could take it
past the budget. Every judgment comes from a stored raw reply that passed
`check_verdict`, or it is `Missing` (`judge_failed` or `not_judged`).

Expected failure: a caller error (bad input, a changed plan, a damaged
run file, a second run on the same file) raises a `JudgeRefused`
(`RunMismatch`, `RunInProgress`) before anything is sent. A provider
failure stops the run and the report names the error class. A refusal, a
cut-off, or a reply that breaks a rule becomes `rejected`, final. No
hostile input raises an untyped error.

Owners: retries belong to `judge_answers` only, and only for
`JudgeTimeout` and `JudgeUnavailable`, at most `max_attempts` times with a
doubling pause; the SDK's own retries are off (`max_retries=0`). A person
decides whether to run again after a stop. Authorization is not enforced
here: the runner (M10-T11) asks each Question as the case's reader, so the
Evidence passed in is already what that reader may see; the judge reads
only that Evidence and never widens it. Cost, tokens, and latency are
recorded per outcome and summed in the report.

## Prediction

Budget $1, two Answers; the first times out twice and then replies, the
second replies at once. Prediction: 4 attempts in total (3 for the first,
1 for the second), pauses of 2 s and 4 s, and the first request's
`cost_usd` holds two worst cases plus the real cost of the reply.
`test_a_timeout_is_tried_again_with_a_growing_pause` covers the first
request (a timeout, then an unavailable provider, then a reply): it
asserts 3 attempts, 2 retries, the pauses `[2.0, 4.0]`, and
`cost_usd == 2 * worst + REPLY_COST`, and passes. The prediction held; the
second request's single attempt follows from the same loop with no pause.

A reply that fails `check_verdict` is not sent again because asking until
a score parses keeps the luckiest draw and biases the hardest cases; a
timeout says nothing about the Answer, so trying again is unbiased.

## What changed

- `src/knowledge_service/evaluation_judge.py` (new):
  `JUDGE_PROMPT_VERSION`, `JUDGE_PROMPT_SHA256`, `INSTRUCTIONS`,
  `OUTPUT_SCHEMA`, the input limits and `MAX_ATTEMPTS`; `JudgeRefused`,
  `RunMismatch`, `RunInProgress`; `JudgeError`, `JudgeTimeout`,
  `JudgeUnavailable`, `JudgeRefusedRequest`, `JudgeMalformedResponse`,
  `JudgeModelDrift`; `JudgeInput`, `JudgeRequest`, `build_request`,
  `plan_sha256`, `Finish`, `JudgeAnswer`, `AnswerJudge`, `check_verdict`,
  `failed_judgment`, `worst_case_cost`; `Status`, `Rejection`, `Outcome`,
  `RunIdentity`, `RunReport`, `JudgeRun`, `judge_answers`.
- `src/knowledge_service/evaluation_judge_openai.py` (new):
  `JudgeSettings` (`ANSWER_JUDGE_*`, default model
  `gpt-5.4-mini-2026-03-17`, effort `none`, 30 s deadline, 1,024 output
  tokens, $0.50 budget, 3 attempts) and `OpenAIAnswerJudge`.
- `tests/test_evaluation_judge.py` (new): 84 tests.
- `tests/test_evaluation_judge_openai.py` (new): 20 tests.
- `docs/evaluation.md`: the "Answer metrics" line about binding now points
  to the new section "Answer judge", added before "Judge policy".

All code and the docs section were extracted from the lesson's code blocks
by a script, so the bytes match the lesson. `ruff format` changed nothing.
No departures.

## Prompt version and hash

- `JUDGE_PROMPT_VERSION`: `answer-judge/1`
- `JUDGE_PROMPT_SHA256`:
  `031ff7cdfaad024e9e1334d2336e096b4c2e802d07742422173faa0d9321f128`
  (matches the lesson).

## Tests

- `uv run pytest tests/test_evaluation_judge.py tests/test_evaluation_judge_openai.py -q`:
  104 passed (84 + 20).
- `make test-unit`: 4840 passed, 1004 deselected.

No integration test: nothing here touches PostgreSQL or Redis.

## Deliberate breaks

Each break was applied by a script, the named test file was run with
`PYTHONDONTWRITEBYTECODE=1`, and the file was restored.

| Break | Failed |
|---|---|
| `build_request` sends `case_id` | `test_the_judge_reads_only_the_question_answer_claims_and_evidence` |
| `check_verdict` without the claim count check | `test_a_malformed_score_is_no_judgment`, `test_any_json_reply_is_a_judgment_or_none` |
| retry condition → `if False:` | `test_a_timeout_is_tried_again_with_a_growing_pause`, `test_a_timeout_on_every_attempt_fails_stops_and_is_sent_again` |
| retry condition → `if attempt < max_attempts:` | `test_an_error_that_retrying_cannot_fix_is_not_retried` (both cases) |
| `spent + worst > budget_usd` → `spent > budget_usd` | `test_the_budget_stops_before_a_call_that_could_pass_it`, `test_a_zero_budget_sends_nothing`, `test_a_cancelled_call_leaves_its_worst_case_spent` |
| no `interrupted` record before the call | `test_a_cancelled_call_leaves_its_worst_case_spent` |
| `carried = Decimal(0)` | `test_a_timeout_on_every_attempt_fails_stops_and_is_sent_again` |
| `is not Status.FAILED` → `is Status.JUDGED` | `test_a_refusal_is_final_and_counted`, `test_a_reply_with_a_lone_surrogate_is_rejected_and_stored` |
| drift check → `if False:` | `test_a_reply_from_another_model_is_drift_and_stops_the_run` |
| `if problem:` → `if False:` | `test_an_answer_the_judge_should_not_give_keeps_the_worst_case_and_stops` |
| `_save_run` mode `0o600` → `0o644` | `test_the_run_file_is_the_restricted_raw_artifact` |
| cost written with `str()` | `test_a_tiny_cost_is_stored_so_the_next_run_can_read_it` |
| identity without `/max-output-…` | `test_every_setting_that_changes_a_verdict_is_in_the_identity`, `test_one_call_carries_the_versioned_prompt_and_the_blinded_input` |
| `max_retries=0` → `max_retries=2` | `test_one_call_carries_the_versioned_prompt_and_the_blinded_input` |

Every break was caught by the test the lesson names.

## Gates

- `make format-check`: 433 files already formatted.
- `make lint`: all checks passed.
- `make typecheck`: 0 errors, 0 warnings.
- `make test-unit`: 4840 passed.
- `make docs-check`: passed.
- `git diff --check`: clean.
- `pre-commit run --files` on the four new files and `docs/evaluation.md`:
  every hook passed, gitleaks included.

## Known limits

- No live call was made in this lesson; the first paid judge run comes
  with calibration (M10-T10) and the runner (M10-T11), and the default
  prices must be checked against the provider's list then.
- A judge score is evidence, not truth: until M10-T10 compares it with
  blinded human ratings, nobody knows how often it agrees with a person.
- One judge reads one Answer at a time; it does not compare two systems
  side by side, and it can still prefer long or confident Answers.
- The run stops at the first failure that is not retried; one bad request
  blocks the rest until a person runs again.
- `rejected` is final for that run file; to re-judge after a rubric fix,
  start a new run file (the fingerprint changes anyway).
- The run file is restricted by file mode and location, not encrypted;
  anyone with the owner's account can read it.
- M10-T04's generation run forgets the spend of a failed request when it
  resends it (lesson block 6); not fixed here.

No external call was made and nothing was spent.

## Reflection (draft for the learner to rewrite)

1. The drift check in `_answered`: the first reply whose served model is
   not `gpt-5.4-mini-2026-03-17` is stored as `failed`
   (`JudgeModelDrift`) and the run stops. The report would have shown the
   judged count up to that point, the stop reason `JudgeModelDrift`, the
   served models seen, and every remaining Answer as `not_judged`, not 40
   judged.
2. The request is `failed` with reason `interrupted`, its attempt counted,
   and its `cost_usd` holds the worst case of the attempt in flight. The
   provider may have billed the call; writing nothing would make the file
   claim less was spent than really was, and the next run's budget check
   would start from a number that is too low.
3. Re-sending keeps the friendliest draw: the hardest cases, where the
   judge struggles to produce a valid reply, would drift towards the best
   level they ever got, so their scores rise with the number of runs. The
   M10-T07 summary already counts `Missing` (`judge_failed`) per
   dimension, and its `floor` counts them as 0.
4. `RUBRIC_SHA256` changes, so `JUDGE_PROMPT_SHA256` and the run identity
   change; the old run file is refused with `RunMismatch` before anything
   is sent. The test that pins the prompt hash fails first
   (`tests/test_evaluation_judge.py`, Part 2), together with M10-T07's
   pinned rubric hash test.
5. Labels and IDs are hints the model cannot ignore (the ID
   `uk-en-error-vpn-4031` even names the topic). The link from reply to
   case stays on our side: `JudgeRequest.case_id` and the outcome's
   `case_id` and `answer_sha256` in the run file.
6. Disagreement on Ukrainian only would show the judge (or the English
   instructions) is not fit for Ukrainian Answers: it needs a per-language
   calibration and threshold, or another judge for that slice. "Full"
   faithfulness for Answers quoting Evidence they were never given would
   show the judge uses its own knowledge instead of the Evidence in the
   payload; then faithfulness from this judge cannot be trusted, and the
   prompt or the check must change, with a new prompt version.
