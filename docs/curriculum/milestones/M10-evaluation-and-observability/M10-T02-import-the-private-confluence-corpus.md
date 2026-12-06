---
id: M10-T02
title: "Import the private Confluence corpus"
milestone: M10
track: critical
depends_on: ["M10-T01"]
estimate: 120m
topics: ["evaluation","opentelemetry","load-testing"]
deliverables: ["private corpus import","committed corpus manifest","table check","synthetic adversarial add-on"]
status: completed
---

# M10-T02 — Import the private Confluence corpus

## Outcome

Turn the learner's real Confluence export (Ukrainian business-analysis pages for an accounting system's banking operations) into a reproducible, private evaluation corpus: page texts stay out of Git, a committed manifest pins them by checksum, tables become searchable text, every Document gets an Access Grant, and a small synthetic add-on covers what real pages lack.

## Why

Evaluation on the data the system is meant to serve measures the real problem, not an invented one. The repository is public, so real text must never be committed, yet runs must stay reproducible: the manifest proves which exact bytes a run used, and a run on different bytes must fail loudly.

## Input

`datasets/private/confluence/` (Git-ignored via `datasets/private/`), from a browser export made on 2026-12-03:

- 99 Markdown pages with front matter (`title`, `source_url`, `page_id`, `page_version`, `exported_at`, `language`, `parent_page_id`, `breadcrumbs`), raw HTML in `raw/`, and `REPORT.md`.
- 26 pages are empty section containers; 39 have 50 words or fewer; 8 exceed 1,500 words (the largest about 16,000).
- More than 100 tables, most posting-rule tables kept as raw HTML with `rowspan`/`colspan`.
- 8 pages titled "Видалити…" are stale copies of live pages.
- 36 identifiers mix Cyrillic and Latin letters (for example a Cyrillic "С" inside an otherwise Latin field name).
- Gliffy diagrams and images are missing on 19 pages.

The learner allowed sending this text to the managed model provider (case generation, judging). It still must not reach Git, logs, or committed artifacts.

## Read

- [Task execution guide](../../TASK-GUIDE.md)
- [Evaluation strategy](../../../evaluation.md)
- [Security model](../../../security.md)
- [Architecture](../../../architecture.md)
- The M10-T01 dataset schema

## Implement

1. Inspect M10-T01's schema and state the invariants before editing: no private text in Git or telemetry; a run refuses a corpus whose bytes differ from the manifest; every Document has exactly one Access Grant.
2. Select Documents: drop empty containers; decide and record what happens to stubs (50 words or fewer) and to the "Видалити…" copies (keep them as deliberately stale Documents for currency cases, not as live truth).
3. Check tables: [ADR 0014](../../../adr/0014-index-tables-as-rows-that-name-their-columns.md) already turns HTML tables with merged cells into rows that name their columns. Confirm it on the largest posting-rule page and record any table it still loses.
4. Preserve identifiers exactly: no Unicode normalization that silently merges mixed-script identifiers; record which slices of later evaluation depend on this.
5. Assign Access Grants by section (for example currency operations, payment orders, loans) to fictional groups, so permission cases have real boundaries.
6. Write the committed manifest (under `datasets/`, outside `private/`): per Document its page ID, version, title hash rather than title, byte size, SHA-256 of the normalized text, Access Grant, and stale flag; plus the export date and normalization version. No page text, title, URL, or person's name.
7. Add a small synthetic add-on (committed, licensed): prompt-injection pages, a public/private twin pair, and anything else the cases in M10-T04 need that the real pages lack. English material comes from M10-T03, not from here.
8. Ingest the corpus through the existing pipeline into a dedicated database and capture counts of Documents, Chunks, and tables per Document.

## Verify and accept

- `git ls-files` and the pre-commit hooks show no private text; a test fails if a committed file contains any private page's text fragment.
- Re-running the import on the same export yields byte-identical normalized text and an identical manifest; editing one private file makes the import refuse with a typed error naming the Document.
- Every table in the largest posting-rule page is searchable by a value and its header together.
- Mixed-script identifiers are stored exactly as exported.
- Run the narrow check, then formatting, lint, types, deterministic tests, and the relevant integration slice.
- Explain what would falsify the chosen design.

## Failure modes and progressive hints

1. Start with one small page and one large posting-rule page before importing all 99.
2. The private files own the text; the manifest owns the proof of which text. Neither the database nor a provider response is the source of truth.
3. If a table loses meaning, inspect the raw HTML in `raw/` before changing the chunker.

## Reflection

- Which failure can occur after the caller believes the import succeeded?
- How does the design behave when the learner re-exports pages with new versions?
- Which test proves no private text leaks into the public repository?

## Agent workflow

**Implementation prompt:** Inspect M10-T02, M10-T01's schema, and the private export's `REPORT.md` (never quote page text in commits, evidence, or logs). Propose a bounded plan for importing the private Confluence corpus with a committed checksum manifest, table normalization, Access Grants, and a synthetic adversarial add-on. Wait for approval, then make only task-scoped changes and report exact checks and external spend.

**Review prompt:** Review M10-T02 for private-text leakage into Git, logs, or evidence; manifest determinism; table normalization fidelity; identifier preservation; and hidden paid/network dependency. Lead with reproducible findings.

## Git checkpoint

Commit only with complete evidence, using intent: `m10-t02: import the private confluence corpus`.
