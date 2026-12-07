# M10-T03 — Snapshot a public technical corpus evidence

Completed: 2026-12-07.

## Invariant

The snapshot folder holds exactly the files the manifest lists, each with
exactly the pinned bytes, and nothing the license inventory does not cover.
Expected failure: a download that differs, a missing file, an unlisted file,
or a network failure, each a typed error naming the file. Owners: the person
running `make public-corpus` owns retries (running it again is the retry);
the corpus is public, so there is no authorization to enforce.

## What changed

- `datasets/public-corpus/selection.json` (new): `kubernetes/website` at
  commit `ee8a16e892f40c5da58832f70c85c5cc31f852ca`, `CC-BY-4.0`, 22
  concept pages, each taken in English and Ukrainian.
- `datasets/public-corpus/manifest.json` (new, written by
  `make public-corpus-manifest`): 44 Document entries and one license entry,
  each with size and SHA-256; no page text.
- `src/knowledge_service/evaluation_public_corpus.py` (new):
  `load_selection`, `build_manifest`, `manifest_text`, `load_manifest`,
  `fetch_snapshot`, `check_snapshot`, `attribution_text`; bounded
  `_download` (one host, no redirect, `identity` encoding only, size limit
  while reading, 10 s connect / 30 s read timeout, 120 s deadline); atomic
  `_write` through `.partial`; `APPROVED_LICENSES = {"CC-BY-4.0"}`.
- `tests/test_evaluation_public_corpus.py` (new): 66 deterministic tests
  against an in-memory fake GitHub, plus 1 `live` test.
- `scripts/fetch_public_corpus.py` (new) and Makefile targets
  `public-corpus`, `public-corpus-manifest`.
- `.gitignore`: `datasets/external/`.
- `docs/evaluation.md`: new section "Public corpus".

The code, data file, and docs section were taken verbatim from the lesson's
code blocks, extracted by a script so the bytes match the lesson exactly.

## Behaviour proved

| Check | Result |
|---|---|
| `make public-corpus-manifest` | `manifest written: 44 Documents` (about 21 s) |
| `make public-corpus` on a fresh folder | `snapshot verified: 44 Documents, 45 downloaded, 0 already present` |
| Second `make public-corpus` | `snapshot verified: 44 Documents, 0 downloaded, 45 already present` |
| Manifest sizes | English 215,669 bytes, Ukrainian 340,246 bytes, `LICENSE` 18,657 bytes |
| One pinned hash changed in a copy of the manifest, fetched into a fresh folder | `ChangedFile: kubernetes/en/concepts/architecture/leases.md: the download differs from the manifest` |
| `ATTRIBUTION.md` | names the authors, `CC-BY-4.0`, the repository and commit, and every file |
| `git check-ignore datasets/external/public-corpus/LICENSE` | path printed (ignored) |
| `pytest tests/test_evaluation_public_corpus.py -m live` | 1 passed |

## Deliberate breaks

Run with `PYTHONDONTWRITEBYTECODE=1`; the module restored from a copy
afterwards (66 passed again).

| Break | Caught by |
|---|---|
| Byte check in `fetch_snapshot` replaced by `if False:` | 2 failed: same-size and shorter cases of `test_a_changed_upstream_file_is_refused_and_not_written` (longer case stopped by the size limit) |
| `return` first in `_refuse_unexpected` | 2 failed: `test_an_unlisted_file_is_refused_before_any_download`, `test_a_file_in_an_unreadable_folder_cannot_pass` |
| `follow_redirects=True` | 1 failed: redirect case of `test_fetch_refuses_a_reply_that_is_not_the_file` |
| `CC-BY-NC-4.0` added to `APPROVED_LICENSES` | 1 failed: `test_selection_refuses_an_unapproved_license` |

## Gates

| Command | Result |
|---|---|
| `pytest tests/test_evaluation_public_corpus.py` | 66 passed, 1 deselected (live) |
| `pyright` on the module, tests, and script | 0 errors |
| `make format-check` | 413 files already formatted |
| `make lint` | all checks passed |
| `make typecheck` | 0 errors, 0 warnings |
| `make test-unit` | 4340 passed, 1003 deselected |
| `make docs-check` | passed (exit 0) |
| `pre-commit run --files` on all changed and new files (new files added with `git add -N`) | all hooks passed, including gitleaks |
| `git diff --check` | passed |

`make test-integration` was not run: the lesson touches no database, Redis,
or service code, and its gate list does not include it.

## Completion review

The two subagent reviewers (Standards, Spec) were skipped by the agreed
rule for lessons whose code is applied verbatim. Spec coverage was checked
against the task's Implement and Verify lists: invariant and owners
(above), English/Ukrainian documentation with a clear license
(`selection.json`), reproducible acquisition manifest (`manifest.json`),
no prohibited material (license allow-list and page path rule, tested),
checksum-based fetch reconstructing the snapshot and license inventory
(runs above), typed failures (tests), bounded external calls and explicit
replay/cancellation (module docstring, tests, `docs/evaluation.md`).

## Security and privacy

The corpus is public under CC BY 4.0; only fingerprints are committed, and
the page text lives in the Git-ignored `datasets/external/public-corpus/`
with the license text and `ATTRIBUTION.md`. Errors name Document IDs and
field names, never page text (`test_errors_never_repeat_page_text`). The
only external calls are GETs to raw.githubusercontent.com at the pinned
commit; no model or paid service is called, so the cost is zero.

## Known limits

- Hugo front matter and shortcodes stay in the text; cleaning belongs to
  ingestion (M10-T11).
- Only the `content/<language>/docs/` layout of one GitHub repository.
- If GitHub dropped the commit, the manifest proves the bytes but nobody
  can rebuild them.
- Downloads are sequential (45 files in seconds; fine at this size).
- A Ukrainian page may be an older translation of its English pair; nothing
  records which English revision it follows.

## Reflection (draft for the learner to rewrite)

1. The bytes are exactly right, yet a Ukrainian page may translate an older
   English revision, so a cross-language case can expect a fact that only
   one of the pair states. No check here compares meaning across languages.
2. The bytes of the 30th file are still in memory, so nothing exists under
   its name; at most `.partial` remains if the stop came during the write.
   The next run deletes `.partial`, keeps the 29 matching files, and
   downloads the rest. A file only gets its name by rename after the size
   and SHA-256 check, so a half page can never be used.
3. The person running the command retries. `ChangedFile` means GitHub served
   other bytes for a pinned commit; retrying would get the same answer or
   hide a real change that needs a human decision.
4. A commit hash names one state forever; `main` moves weekly. A case
   written against `main` today would, in three months, test a different
   page, and a failure could not tell a worse system from a changed page.
5. Whether the "share alike" condition would bind adapted text, such as
   Evaluation Cases and Answers quoting the pages, and whether the project
   can accept that obligation.
6. Two fetches of one commit giving different bytes would mean the raw
   endpoint is not content-addressed (for example, line-ending or encoding
   changes on GitHub's side); we would hash after a defined normalization
   or mirror the files. If GitHub stopped serving by commit hash, the
   manifest would still prove the content, and we would fetch from a Git
   clone at that commit or a mirror instead.
