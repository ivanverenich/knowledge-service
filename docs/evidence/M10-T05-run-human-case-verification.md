# M10-T05 — Run human case verification evidence

Completed: 2026-12-09.

## Invariant

A case enters a released dataset only when a reviewer has set all six
checks (`natural`, `evidence`, `claims`, `permissions`, `languages`,
`split`) to `pass` for the exact draft content now in the run file, its
evidence still resolves with the right visibility against the current
corpus, and its family decides its split. A released version file never
changes. Expected failure: `natural` and `evidence` fail most often,
because M10-T04 checks only shape and citations, not truth (borne out
below: two `natural` and one `evidence` failure). Owners: the person
running `make eval-review` and `make eval-release` owns retries; a refused
command changes nothing that matters and is simply run again.
Authorization is checked only as data here (each case's reader against the
corpus group map); M10-T11 enforces it with a token per Question.

## What changed

- `src/knowledge_service/evaluation_review.py` (new): `Check`, `Verdict`,
  `LoadedDraft`, `Entry`, `Review`, `Selection`, `Released`;
  `InvalidReview`, `StaleReview`, `EvidenceMismatch`; `load_drafts`,
  `new_review`, `load_review`, `save_review`, `extend_review`,
  `seed_family`, `seeds`, `of_corpus`, `worksheet`, `split_for`,
  `select_cases`, `release_dataset`.
- `scripts/review_candidate_cases.py` (new): `prepare` and `release`.
- `Makefile`: targets `eval-review` and `eval-release`, added to `.PHONY`.
- `tests/test_evaluation_review.py` (new): 60 tests.
- `docs/evaluation.md`: new section "Human verification".
- `datasets/evaluation/public-corpus-cases.releases.json` (new, committed):
  version 1 and its hash.
- `docs/lessons/M10-T05-run-human-case-verification{,.uk}.md`: test block
  import fixed (see below).

The module, script, Makefile targets, and docs section were extracted from
the lesson's code blocks by a script, so the bytes match the lesson.
One departure: the lesson's test imported `from tests.generation_fakes`,
which passed under `python -m pytest` but failed collection under
`make test-unit` (`No module named 'tests'`). It now reads
`from generation_fakes import ...`, like the other M10 tests, and both
guides were updated to match.

## Review counts (public corpus, run `public-corpus-seed1-n1`)

| Draft | Result | Failed check |
|---|---|---|
| `same-language-en-001` | dropped | `natural` |
| `same-language-uk-001` | kept, `test` | — |
| `cross-language-en-001` | kept, `dev` | — |
| `identifier-en-001` | kept, `test` | — |
| `unanswerable-en-001` | dropped | `natural` |
| `unanswerable-uk-001` | dropped | `evidence` (another corpus page partly answers) |

Kept 3 (dev 1, test 2), dropped 3, to review 0. Every entry has six
explicit answers. No two drafts shared evidence, so no family was merged.

Who decided: at the learner's request Claude read each draft against its
evidence and searched the corpus, then set the verdicts it held with
confidence of at least 95%. The two below that threshold were put to the
learner, who decided them: `identifier-en-001` `natural` = pass and
`unanswerable-uk-001` `evidence` = fail. The review file names the
pseudonym `reviewer-one`.

## Release

| Command | Output |
|---|---|
| `make eval-review ARGS="--corpus public-corpus"` (no reviewer, no file) | `review refused: a new review needs --reviewer`, exit 1 |
| `make eval-review ARGS="--corpus public-corpus --reviewer reviewer-one"` | `drafts 6: added 6, reset 0 that changed`; `to review 6` |
| Same again | `added 0, reset 0 that changed` |
| `make eval-release ARGS="--corpus public-corpus"` | `kept 3 (dev 1, test 2), dropped 3, to review 0`; `released public-corpus-cases version 1`, sha256 `146e3c216608afd3f9aa0b84caf090d531f26ac1ce42bf1c4bdf40a267e18f44` |
| Same again | `unchanged: the latest version holds these cases` |

Release log `datasets/evaluation/public-corpus-cases.releases.json`:
sha256 `1cbd7fd56e2eb90d6655db1e49ec3e2401dd357e6b0dee7b6203f56100c2dc74`,
dataset ID `d4f75537-df5a-40bd-bc95-3d55f53cfce5`. The version file lies
under the Git-ignored `datasets/private/evaluation/`; `git status` shows
nothing from `datasets/private/`.

Progress toward the ~200-case target: 3 released, about 197 to go. Next
batches: more public drafts (`make eval-drafts ARGS="--per-target 3 --seed 2"`)
and the learner's own private Confluence run, each reviewed and released
as a new version.

## Deliberate breaks

Run with `PYTHONDONTWRITEBYTECODE=1`; the module was restored from memory
afterwards and 60 passed again.

| Break (in `evaluation_review.py`) | Named test failed | Also failed |
|---|---|---|
| `all(` → `any(` in `Entry.kept` | `test_an_entry_is_kept_only_when_every_check_passes` | `test_only_drafts_with_six_passing_checks_become_cases` |
| `if loaded.sha256 != entry.draft_sha256:` → `if False:` | `test_a_changed_draft_starts_again_from_todo` | — |
| `_check_visibility(case, group_of)` deleted | `test_evidence_the_reader_contradicts_is_refused` (3 parameters) | `test_evidence_the_corpus_no_longer_holds_is_refused` |
| `_check_shared_evidence(cases)` deleted | `test_two_families_expecting_one_chunk_are_refused` | — |
| `_make_folders(folder, log.parent)` → `_make_folders(folder)` | `test_a_release_makes_the_folders_it_needs` | — |
| `if path.exists() or path.is_symlink():` → `if False:` | `test_a_released_version_is_never_replaced` | — |
| label comparison → `if False:` | `test_a_hand_edited_draft_is_refused` (2 parameters) | — |

## Gates

| Command | Result |
|---|---|
| `pytest -q tests/test_evaluation_review.py` | 60 passed |
| `ruff format --check`, `ruff check`, `pyright` on the new files | clean, 0 errors |
| `make format-check` | 423 files already formatted |
| `make lint` | all checks passed |
| `make typecheck` | 0 errors, 0 warnings |
| `make test-unit` | 4517 passed, 1004 deselected |
| `make docs-check` | passed (exit 0) |
| `pre-commit run --files` on all new and changed files (new files added with `git add -N`) | exit 0, all hooks passed |
| `git diff --check` | passed |

No integration test: nothing here touches PostgreSQL or Redis.

## Completion review

The two subagent reviewers (Standards, Spec) were skipped by the agreed
rule for lessons whose code is applied verbatim; the one departure (the
test import) is proved by `make test-unit` collecting and passing the
file. Spec coverage against the task: invariant and owners (above); review
workflow with the six named checks (`Check`, review file, worksheet); only
reviewed cases released (`select_cases`, release above); success, boundary,
and typed failure tests (60); versioned, redacted artifacts with explicit
replay (`unchanged` rerun, committed log holds only hashes); external
calls bounded (none made); falsification (reflection 6).

## Security and privacy

Both commands are offline and free; external spend for this lesson: $0.
Command output and errors hold counts, IDs, checks, and hashes. The review
file, worksheet, and released version quote the corpus and stay under
`datasets/private/`. This file holds counts, IDs, and hashes only, never a
Question or claim. Only the public Kubernetes corpus was read; no private
Confluence text was opened.

## Known limits

- 3 of about 200 cases: the target needs more batches and the Confluence
  corpus.
- The verdicts were proposed by a model and confirmed by the learner only
  where the model was unsure. Before these cases serve as human labels for
  judge calibration (M10-T10), the learner should re-read them, so the
  judge is not calibrated against another model.
- `unanswerable` checking across the corpus is done by hand (keyword
  search); the tool does not do it.
- The calibration of 30–50 cases by a second bilingual reviewer is not
  built.
- Every public page exists in both languages, so a cross-language case
  always has a same-language twin page that also answers it.

## Reflection (draft for the learner to rewrite)

1. `unanswerable-uk-001`'s `evidence` check took longest: no
   node-pressure-eviction page is in the corpus, but `pod-qos.md` explains
   that QoS class sets the eviction order, a partial answer. Labelled
   unanswerable, it would punish a system that answers honestly.
2. The edited draft gets a new fingerprint. `make eval-release` refuses
   with `StaleReview`; `make eval-review` resets that entry to `todo`. Safe,
   because a `pass` can only belong to bytes someone read.
3. Version 1: hand-picked `test` cases drift toward easy or favoured ones.
   By version 3, cases moved between splits would mean someone had already
   tuned on cases now in `test`, inflating its score.
4. The release refuses with `SplitLeakage`. If they were split, tuning
   retrieval on the `dev` twin would find the same Chunk for the `test`
   twin, so `test` would measure memory, not generalization.
5. The next release's `_check_visibility` sees the reader can now see
   evidence the case says is forbidden and refuses with `EvidenceMismatch`.
6. Rising `test` scores with no user-visible gain would mean the cases do
   not represent real Questions (or `test` leaked); ten-second all-pass
   reviews would mean the six checks are a ritual, not a gate.
