# M10-T04 — Generate candidate Evaluation Cases evidence

Completed: 2026-12-07.

## Invariant

A draft holds model text only in its Question and claims; its labels,
evidence, and reader come from the plan. A run never starts a call whose
worst case would pass the budget, and running it again never resends a
finished request. Expected failure: a reply that has the schema's shape but
breaks a rule (a claim citing a Passage it was not given, a multi-hop case
using one Passage, a Question in the wrong language) is rejected with a
reason, not drafted. Owners: the person running `make eval-drafts` owns
retries (running it again is the retry; nothing retries inside a run).
Authorization does not apply here; the plan records the reader each case is
asked as, and M10-T11 enforces it when it runs the case.

## What changed

- `src/knowledge_service/evaluation_passages.py` (new): `CorpusText`,
  `Passage`, `passages()`, `without_front_matter()`, `identifiers()`; only
  Chunks a (Document path, heading path) pair finds exactly once.
- `src/knowledge_service/evaluation_generation.py` (new): prompt
  `case-generator/1` with `PROMPT_SHA256`, eight `Target`s and their labels,
  `plan_requests()` with a seed per target and language, `check_answer()`,
  `DraftCase.as_case()`, the `CaseWriter` port, `worst_case_cost()`, and the
  resumable `generate()` (lock, atomic save, failed calls counted at their
  worst case).
- `src/knowledge_service/evaluation_generation_openai.py` (new):
  `CaseGenerationSettings` and `OpenAICaseWriter` (Responses API, strict
  schema, `store=False`, `max_retries=0`, deadline, typed errors).
- `scripts/generate_candidate_cases.py` (new) and Makefile target
  `eval-drafts`; `.env.example`: `CASE_GENERATION_*` settings.
- `tests/generation_fakes.py`, `tests/test_evaluation_generation.py`,
  `tests/test_evaluation_generation_openai.py` (new): 117 deterministic
  tests plus 1 `live` test.
- `docs/evaluation.md`: new section "Candidate cases".

The code, docs section, and settings were taken verbatim from the lesson's
code blocks, extracted by a script so the bytes match the lesson exactly.

## Behaviour proved

| Check | Result |
|---|---|
| `PROMPT_SHA256` | `16b111678ff394ab700aae6acc3f9a711fadef051ea12c2ead173abb2a92b6cd`, as pinned |
| `make eval-drafts ARGS="--dry-run --per-target 1"` with the private export present | 347 Passages, 13 requests, worst case $0.0973; no call |
| Same dry run, public corpus only | 292 Passages, 10 requests, worst case $0.0751; no call |
| Paid run, public corpus only, `--per-target 1` (seed 1) | sent 10; drafted 6, rejected `bad-claims`=1, `missing-hop`=2, `wrong-language`=1; 7,353 tokens in, 894 out; $0.0095 |
| Same command again | sent 0, skipped 10 already finished; spent still $0.0095 |
| Latency per call | 1.0–3.4 s |
| Run file | `datasets/private/drafts/public-corpus-seed1-n1.json`; not listed by `git status` |
| Every draft | `origin` names `openai/gpt-5.4-mini-2026-03-17` and `case-generator/1`; no split, no reviewer |

The paid run used the public corpus only: the command was started through a
wrapper that pointed its export path at a missing folder, so no private
Confluence text was sent to OpenAI. The first private run is the learner's.
The live adapter test and the `--per-target 3` batch were not run.

Reading the six drafts: one Question asks about a "What's next" list (a
heading, not a topic a colleague would ask about); the Ukrainian
unanswerable draft may be answerable from another page about eviction.
Both are for the human review in M10-T05.

## Deliberate breaks

Run with `PYTHONDONTWRITEBYTECODE=1`; the module restored afterwards
(`PROMPT_SHA256` unchanged, 117 passed again).

| Break (in `evaluation_generation.py`) | Caught by (exactly one failed) |
|---|---|
| "company knowledge base." → "company wiki." in the first instruction sentence | `test_the_prompt_is_pinned_to_its_version` |
| `if request.target is Target.MULTI_HOP and {` → `if False and {` | `test_a_multi_hop_reply_must_use_both_passages` |
| `_save_run(...)` before `for request in requests:` deleted | `test_a_folder_that_cannot_hold_the_run_file_fails_before_any_call` |
| `cost_usd=worst,` → `cost_usd=Decimal(0),` | `test_a_failed_call_counts_its_worst_case_against_the_budget` |
| `fcntl.flock(...)` → `pass` | `test_a_second_run_of_the_same_file_waits_for_nobody_and_is_refused` |

## Gates

| Command | Result |
|---|---|
| `pytest tests/test_evaluation_generation.py tests/test_evaluation_generation_openai.py` | 117 passed, 1 deselected (live) |
| `pyright` on the modules, script, and tests | 0 errors |
| `make format-check` | 420 files already formatted |
| `make lint` | all checks passed |
| `make typecheck` | 0 errors, 0 warnings |
| `make test-unit` | 4457 passed, 1004 deselected |
| `make docs-check` | passed (exit 0) |
| `pre-commit run --files` on all changed and new files (new files added with `git add -N`) | all hooks passed, including gitleaks |
| `git diff --check` | passed |

`make test-integration` was not run: the lesson touches no database, Redis,
or service code, and its gate list does not include it.

## Completion review

The two subagent reviewers (Standards, Spec) were skipped by the agreed
rule for lessons whose code is applied verbatim. Spec coverage was checked
against the task's Implement and Verify lists: invariant and owners
(above), versioned prompt and tool (`PROMPT_VERSION`, `PROMPT_SHA256`,
pinned test), bilingual, cross-language, multi-hop, unanswerable,
identifier, table, and adversarial targets (plan), output kept as untrusted
drafts with model and prompt provenance (run file), success, boundary, and
typed failure tests, bounded external calls with explicit replay and
cancellation (budget check, `max_retries=0`, deadline, lock, atomic save,
replay run above), cost and latency recorded per request.

## Security and privacy

Drafts quote corpus text, so the run file lives in the Git-ignored
`datasets/private/drafts/`. The command prints only counts, tokens, and
dollars; errors name request IDs, reasons, and field names, never text.
This file holds counts and dollars only. Total external spend: $0.0095.

## Known limits

- A Confluence page without headings inside its text cannot be named by a
  schema-1 reference, so it never seeds a case.
- The language check counts scripts, so an English Question with a long
  Ukrainian quotation may be rejected.
- `unanswerable` means "this Passage does not answer", not "the corpus does
  not answer"; M10-T05 must check the whole corpus.
- Injection cases are abstention cases: a hostile Chunk cannot also be
  expected evidence.
- A rejected reply is not stored, so learning why takes another call.
- An SDK error raised as a plain `TypeError` is not translated into
  `GeneratorError`.
- Hugo shortcodes stay in Passage text; only front matter is cut.
- The command has no switch for the public corpus alone; it reads the
  private export whenever the folder exists.

## Reflection (draft for the learner to rewrite)

1. Every check is about shape and citations, not truth. A draft can still
   ask an unnatural Question (the "What's next" draft above) or be labelled
   unanswerable while another page answers it (the Ukrainian eviction
   draft).
2. Request 17 has no outcome in the run file, because outcomes are saved
   only after a reply. The next run sends it again, so it may be paid
   twice: at most one unrecorded call per stop.
3. `PROMPT_VERSION` and the pinned `PROMPT_SHA256` in the test. The old
   command against the old run file is refused with `RunMismatch`, because
   the file records the old version and hash.
4. Because a reply's shape proves nothing about its values. A reply that
   set `answerability` to `answerable` and put the treasury page in the
   expected evidence for a `/payments` reader would reward the system that
   reveals the limit.
5. `test_a_failed_call_stops_the_run_and_the_next_run_resends_it`: it
   asserts the writer was sent exactly the first three request IDs, so a
   retry of the failed third request inside the run would add it again and
   fail the test. It uses `GeneratorUnavailable`; a twin with
   `GeneratorTimeout` would pin the timeout case named in the question.
6. If most `unanswerable` drafts were answerable elsewhere, choosing
   unanswerable cases from one Passage is wrong; they would need a
   corpus-wide check. If most `cross-language` drafts were translated
   sentences of the evidence, they would test translation, not retrieval,
   and the prompt would need to ask for paraphrase.
