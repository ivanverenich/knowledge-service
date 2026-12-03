# M10-T01 — Version Evaluation Datasets evidence

Completed: 2026-12-03.

## Invariant

A dataset version loads only when the release log lists the SHA-256 of its
exact bytes, and every case says who asks, what a correct Answer must say
with which evidence, and what must never leak. A family and a Question
(ignoring case, spacing, and punctuation) stay in one split, and no error
repeats a Question, claim, or heading, not even in a linked error.

## What changed

- `src/knowledge_service/evaluation_datasets.py` (new): the errors
  (`InvalidEvaluationDataset`, `IncompleteSecurityCase`, `SplitLeakage`,
  `UnreleasedVersion`, `ChangedVersion`), the labels, `EvidenceReference`,
  `Claim`, `Reader`, `CaseOrigin`, `EvaluationCase`, `CorpusPin`,
  `DatasetMetadata`, `EvaluationDataset`, and `load_dataset` with its strict
  file models, bounded reader, and quiet JSON parser.
- `tests/test_evaluation_datasets.py` (new): 99 tests.
- `docs/evaluation.md`: new section "Dataset versions" with the file format
  and the loader's rules.

The code and tests were taken verbatim from the lesson's code blocks
(extracted by a script, plus the `_parse` signature the lesson gives in
words). `make format` changed nothing in them, and a scan found no invisible
or control characters.

## Behaviour proved

- A released file loads with its metadata; its values are frozen, reprs hide
  private text, and `Reader.authorization_context(issuer)` gives the same IDs
  a token from that issuer would.
- Versions: unreleased (`UnreleasedVersion`), one changed byte
  (`ChangedVersion`), wrong `parent_version`, a log for another dataset, a
  log out of order, two versions with the same bytes, a non-canonical ID, and
  a bad date are all refused.
- Answerability: an `answerable` case needs evidence, supported claims, and
  the evidence language; an `unanswerable` case names none of them.
- Security: a permission case without `forbidden_evidence` and an injection
  case without hostile evidence raise `IncompleteSecurityCase`; a Chunk with
  two roles is refused.
- Splits: a family across splits and the same Question across splits (six
  spellings) raise `SplitLeakage`; permission pairs in one family are
  allowed; both splits are required.
- The file: not JSON, repeated keys, `NaN`, invalid UTF-8, deep nesting,
  unknown fields, wrong types, too large, a directory, and a pipe swapped in
  are refused without waiting.
- Quiet: a marker planted in every field never appears in a message, and no
  error has a `__cause__` or `__context__`.

Lesson checks: `Claim('A fact.', ())` ends with `InvalidEvaluationDataset: a
claim must cite 1 to 50 evidence positions`; `load_dataset` on a missing
path ends with `InvalidEvaluationDataset: the file is missing or not a
regular file`.

## Deliberate breaks

Each break was applied in turn, `tests/test_evaluation_datasets.py` was run
with `PYTHONDONTWRITEBYTECODE=1`, and the file was restored from an
in-memory copy (99 passed again afterwards).

| Break | Where | Caught by |
|---|---|---|
| `if False:` for the split comparison | `_check_leakage` | `test_a_family_split_across_dev_and_test_is_leakage` |
| `question` for `question.translate(_APOSTROPHES)` | `_question_key` | `test_a_question_typed_differently_is_still_the_same_question` |
| `if False:` for the permission check | `_check_security` | `test_a_permission_case_names_what_its_reader_must_not_see` |
| `if False:` for the released hash comparison | `load_dataset` | `test_one_changed_byte_in_a_released_version_is_refused` |
| drop `or not self.claims` | `_check_answerability` | `test_an_answerable_case_names_evidence_and_supported_claims` |
| drop `type(self.evidence) is not tuple or` | `Claim.__post_init__` | `test_values_built_in_code_follow_the_same_rules` |
| raise inside `except ValidationError` | `_parse` | `test_no_error_links_to_an_error_that_holds_the_text` (3 tests failed) |
| `if False:` for the both-splits check | `EvaluationDataset.__post_init__` | `test_every_split_needs_a_case` |

All eight were caught.

## Gates

| Command | Result |
|---|---|
| `pytest -q tests/test_evaluation_datasets.py` | 99 passed |
| `make format` | 404 files left unchanged |
| `make lint` | all checks passed |
| `make typecheck` | 0 errors, 0 warnings |
| `make test-unit` | 4228 passed, 999 deselected |
| `make docs-check` | passed (exit 0) |
| `git diff --check` (new files added with `git add -N`) | passed |
| `pre-commit run --files` on the three changed files | all hooks passed, including gitleaks |

No integration test: the module reads two local files and touches no
database, queue, or provider.

## Completion review

The two subagent reviewers (Standards, Spec) were skipped by the agreed
rule for lessons whose code is applied verbatim: the lesson was reviewed
when it was written, and the checks above prove the copy. Spec coverage was
checked against the lesson's mapping table: immutable metadata, case schema,
lineage, splits, Authorization Context, language direction, expected
evidence and claims, answerability, leakage and incomplete-security
refusals, typed failures, and quiet errors each have code and a test.

## Security and privacy

Errors name fields, indexes, case IDs, and families only; unknown keys are
shown as `<unknown>`; every parser error is raised outside its `except`
block, so no traceback carries the file's text. A dataset built on the
private corpus lives under the Git-ignored `datasets/private/`; only its
release log of hashes is committed. No fixture contains a token-shaped
string.

## Known limits

- Look-alike letters are not merged, and a paraphrase given another family
  is not caught; both are the human reviewer's job in M10-T05.
- The release log is trusted; changing old bytes together with their log
  entry passes the loader. Review of `releases.json` in Git is the guard.
- No conversation history or preparation steps; they need schema version 2.
- `corpus.manifest_sha256` is stored but not yet compared with the M10-T02
  manifest; the M10-T11 runner does that.
- The old seed format in `retrieval/evaluation_dataset.py` stays for the
  M05 and M06 comparisons.
- Worst case about two seconds for a crafted 5 MB file whose characters
  expand 18 times under Unicode normalization; time grows linearly.

## Reflection (draft for the learner to rewrite)

1. The next load raises `ChangedVersion`: the bytes no longer match the
   SHA-256 logged for version 3. The fix should have been version 4 with
   `parent_version: 3` and a new log entry.
2. That every permission and injection case actually names its forbidden or
   hostile evidence, and that the run checked Candidates, Evidence, and
   Citations against it. A case that names nothing to leak passes always.
3. No: different families and different words get different Question keys.
   The human reviewer in M10-T05 should catch it, by grouping translations
   into one family.
4. A group path is how the identity provider names a group in the token;
   the ID is derived from the issuer with `group_id_for`. A stored ID would
   tie the file to one issuer, so the same dataset would read the wrong
   reader (or nobody) in another environment.
5. An error raised inside an `except` block keeps the parser's error as
   `__context__`. `JSONDecodeError` holds the whole document in `doc`, and a
   logger or error tracker that records the chained exception and its
   attributes would store the file's text.
6. A test score in M10-T13 or M10-T17 that rises together with dev tuning
   while a reviewer finds translated or reworded twins across splits. The
   first rule to change would be the Question key, or requiring a shared
   family for translations of one fact.
