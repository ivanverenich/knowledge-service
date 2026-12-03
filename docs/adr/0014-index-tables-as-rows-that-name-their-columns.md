---
status: accepted
---

# Index tables as rows that name their columns

M10 evaluates on a real Confluence export (M10-T02). Its pages keep most
tables as raw HTML inside Markdown, with `rowspan` and `colspan`, and the
Markdown parser dropped all raw HTML. On the posting-rule pages only 4 to 12
percent of the words reached the index. Keeping the HTML as plain rows would
not have been enough either: a merged cell holds its value only in its first
row, so the rows below it lose their subject, and a chunk cut from the middle
of a table loses the header row that says what each value is.

Every table, whatever its format, now becomes one line per row in which each
value follows the label of its column:

```text
Operation: Buy 1 · Field: Account · Value: doc.account
```

- **Grid.** A cell spanning rows or columns fills every position it covers,
  as a merged cell looks in a spreadsheet (`parsers/tables.py`).
- **Labels.** The leading rows made only of header cells label the columns;
  several header rows join their labels with ` / `. A table without header
  rows keeps plain rows, cells separated by ` | `.
- **HTML in Markdown.** A raw HTML block goes through the HTML parser, which
  already strips anything executable, and only its tables are kept. All other
  raw HTML is still dropped, so Markdown still never trusts HTML as markup.
  A table inside a table cell is read as that cell's text.
- **Chunking.** A table over the chunk budget is cut between rows, without
  overlap; only a single row over the budget falls back to windows.
- **Limits.** At most 100 columns (`TableTooWide`), and at most 2,000,000
  characters of table text per document (`DocumentTooLarge`), because rows
  repeat their labels.

## Considered options

- **Plain rows, merged cells left empty** (the HTML parser's old behaviour):
  rows below a merged cell lose their subject.
- **Repeat the header row in every chunk:** breaks the invariant that a chunk
  is an exact span of the document's reading text, which citations rely on.
- **Rows with labels** (chosen): every row is self-contained, so cutting
  anywhere between rows loses nothing, and offsets stay exact.

## Consequences

- On that export, 97 percent of distinct words now reach the index, and no
  chunk exceeds 256 tokens. Tables get larger: labels repeat on every row.
- The parser versions became `markdown/2` and `html/2`, and
  `CHUNKER_VERSION` became `structure/2`, so the index configuration changes
  and existing vectors belong to the old one; content fingerprints change for
  every Document with a table, so the next synchronization re-chunks them.
- `ChunkSource.table_header` (M03-T11) is gone: a chunk starting inside a
  table no longer needs the header, because every row names its columns.
- A table whose HTML is split by blank lines arrives as several raw HTML
  blocks, and only the part holding `<table>` is kept. The export does not
  do this; a source that does needs the blocks joined first.
- Lesson guides and evidence written before this decision show the old
  ` | ` rows and `table_header`. They record the code at their commit and are
  not rewritten.
