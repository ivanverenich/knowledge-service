# M10-T02 — Import the private Confluence corpus evidence

Completed: 2026-12-05.

## Invariant

No private page text reaches Git, logs, or committed artifacts; a run
refuses an export whose bytes differ from the committed manifest, naming
the Document by corpus path only; every Document has exactly one Access
Grant.

## What changed

- `src/knowledge_service/evaluation_corpus.py` (new): reads the export,
  cuts off the front matter, keeps the text exactly (line endings only),
  selects Documents (containers out, stubs and "Видалити…" copies flagged),
  maps each to one group by walking up to its section, builds and checks the
  manifest, and exposes `ExportSource` for `synchronize_source`.
- `src/knowledge_service/evaluation_corpus_import.py` (new): fixed Source
  IDs, `import_corpus` through the normal pipeline without embedding, and
  the per-Document Chunk and table report.
- `scripts/import_private_corpus.py` (new) and Makefile targets
  `eval-corpus`, `eval-corpus-manifest` (own database
  `knowledge_service_eval`).
- `datasets/confluence/access.json` (12 sections to 5 groups) and
  `datasets/confluence/manifest.json` (IDs, versions, sizes, hashes,
  groups, flags; no title, address, or text).
- `datasets/confluence-addon/`: README and six invented pages (public and
  private twin, injection in prose and in a table cell, contradiction pair).
- Tests: `tests/test_evaluation_corpus.py` (42),
  `tests/test_private_corpus.py` (4, skip without the export),
  `tests/test_evaluation_corpus_integration.py` (3).
- `docs/evaluation.md`: new section "Evaluation corpus".

The code, data files, and docs section were taken verbatim from the lesson's
code blocks, extracted by a script so the bytes match the lesson exactly.

## Behaviour proved

| Check | Result |
|---|---|
| `make eval-corpus-manifest` | `manifest written: 73 Documents, 26 excluded, 6 add-on pages` |
| `make eval-corpus` | `total: 79 Documents, 853 Chunks, 146 tables` |
| Second `make eval-corpus`, outputs compared with `cmp` | identical |
| One space appended to the largest page of a copy of the export | `ChangedDocument: confluence/144707300: size_bytes, text_sha256 changed` |
| Manifest keys | `addon`, `corpus`, `documents`, `excluded`, `exported_at`, `manifest_version`, `normalization_version`; entries hold only IDs, numbers, SHA-256 values, group, and flags |

Tables: the largest posting-rule page (144707300) has every data cell next
to its column label, judged by a separate stdlib HTML parser. Corpus-wide, 8
of 126 HTML tables on 6 pages still lose their labels (5 without header
cells, 3 with a header row that ends in an empty `<td>`). They are recorded
for a later chunker fix and not changed here.

Identifiers: no Unicode normalization is applied, and the private test
proves the mixed-script identifiers reach the Chunks unchanged. Later
slices that depend on this are lexical search on field names and citation
matching against exact identifiers.

## Deliberate breaks

Run with `PYTHONDONTWRITEBYTECODE=1`; each file restored afterwards (46
passed again).

| Break | Caught by |
|---|---|
| Upper-cased 8-word quote in a new file `planted.md`, `git add -N` | `-k quotes`: `assert ['planted.md'] == []` |
| `LABEL_SEPARATOR = " = "` in `parsers/tables.py` | `-k table`: `page 144707300: 1947 values` |
| NFKC normalization in `_page` | `tests/test_evaluation_corpus.py -k exactly`: 1 failed |

## Gates

| Command | Result |
|---|---|
| `pytest tests/test_evaluation_corpus.py` | 42 passed |
| `pytest tests/test_private_corpus.py` (also after the new files were added with `git add -N`) | 4 passed |
| `make format-check` | 410 files already formatted |
| `make lint` | all checks passed |
| `make typecheck` | 0 errors, 0 warnings |
| `make docs-check` | passed (exit 0) |
| `make test-unit` | 4274 passed, 1002 deselected |
| `make test-integration` | 994 passed, 4282 deselected |
| `pre-commit run --files` on all changed and new files | all hooks passed, including gitleaks |
| `git diff --check` | passed |

## Completion review

The two subagent reviewers (Standards, Spec) were skipped by the agreed
rule for lessons whose code is applied verbatim. Spec coverage was checked
against the task's Implement and Verify lists: invariants, selection,
table check, exact identifiers, Access Grants by section, manifest without
text, synthetic add-on, ingestion with counts, leak test, re-import
determinism, and typed refusal each have code, a test, or a run above.

## Security and privacy

Page text stays in the Git-ignored `datasets/private/confluence/`. This
file holds only counts and page IDs. Errors name page IDs and corpus paths;
`ExportedPage` hides title, address, and text from `repr`; `_read` drops the
OS error, whose message would repeat the file name (the page title). The
import calls no model and sends nothing to a provider.

## Known limits

- The leak test misses quotes shorter than eight words and titles shorter
  than three words.
- A title hash can be confirmed by someone who guesses the title.
- Stale means titled "Видалити…"; a stale page with a normal title is not
  detected.
- 8 tables lose their labels (see above).
- The leak test runs only where the export exists, not in CI; the local
  pre-commit hook is the guard.

## Reflection (draft for the learner to rewrite)

1. A page can keep valid bytes but stop being true: the rule it describes
   changed in the business, not in Confluence. Also, the 8 unlabelled tables
   import without error, yet a search for a value with its header misses
   them.
2. `make eval-corpus` fails first with `ChangedDocument` (or
   `MissingDocument`/`UnexpectedDocument`) naming the first page by ID,
   before the database is opened. After reviewing the changes, run
   `make eval-corpus-manifest`; the Git diff shows the 10 changed entries.
   A dataset released against the old manifest keeps its old `CorpusPin`
   SHA-256, so the M10-T11 runner will refuse it on the new corpus until a
   new dataset version pins the new manifest.
3. `test_no_committed_file_quotes_a_private_page`. It cannot see a
   paraphrase, a quote of seven words or fewer, text inside a binary file,
   or anything sent outside Git (a log line, an error tracker). Example: a
   commit message or a test fixture that rewords one posting rule.
4. The address is part of the Document's metadata and its citation target;
   a moved page with the same text would cite a different place. Pinning
   its hash makes that change visible and refused.
5. Titles are not stable or unique (twins, "Видалити…" copies), while the
   parent chain is the export's structure. A new section in a re-export has
   no entry in `access.json`, so the import raises `UnmappedSection` and
   stops instead of guessing a group.
6. If a stale copy scored higher than its live page, the stale flag is not
   reaching retrieval or ranking, so currency cases would reward the wrong
   answer. If a permission case found a page of another group, the group
   walk or the grant is wrong, which breaks the one-grant invariant.
