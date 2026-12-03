"""Turn a table's cells into rows of text that each stand on their own.

A table is read as a grid: a cell spanning several rows or columns fills every
position it covers, the way a merged cell looks in a spreadsheet. The leading
rows made only of header cells label the columns. Every other row becomes one
line that names each value's column, such as `Account: 312 · Currency: UAH`,
so a line still makes sense when the chunker cuts the table between rows and
the header row ends up in another chunk. A cell spanning columns under several
labels appears once in its row, under the label of its first column.

A table without header rows keeps one line per row, cells separated by ` | `.
A cell spanning several columns under one label appears once.

The grid is at most `MAX_TABLE_COLUMNS` wide. Rows repeat their labels, so the
text can grow much larger than the source; a `TableBudget` caps the total for
one document.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from knowledge_service.ingestion.parsers.structure import (
    DocumentParseError,
    DocumentTooLarge,
)

MAX_TABLE_COLUMNS = 100
MAX_TABLE_CHARACTERS = 2_000_000
MAX_LABEL_CHARACTERS = 100
MAX_ROWSPAN = 65_534
FIELD_SEPARATOR = " · "
LABEL_SEPARATOR = ": "
CELL_SEPARATOR = " | "
VALUE_SEPARATOR = " / "


class TableTooWide(DocumentParseError):
    """A table has more columns than the parser accepts."""


@dataclass(frozen=True, slots=True)
class TableCell:
    """One cell as written in the source.

    `rowspan` 0 means the cell reaches the end of the table, as in HTML.
    """

    text: str
    header: bool = False
    rowspan: int = 1
    colspan: int = 1


class TableBudget:
    """The characters of table text one document may still produce."""

    def __init__(self, limit: int = MAX_TABLE_CHARACTERS) -> None:
        self._limit = limit
        self._remaining = limit

    def spend(self, characters: int) -> None:
        self._remaining -= characters
        if self._remaining < 0:
            raise DocumentTooLarge(
                f"table text exceeds {self._limit} characters for one document"
            )


def span(value: str | None, *, limit: int) -> int:
    """Read a `rowspan` or `colspan` attribute the forgiving way browsers do."""
    digits = (value or "").strip()
    if not digits.isascii() or not digits.isdigit():
        return 1
    return min(int(digits), limit)


# A grid position: the cell covering it, numbered in source order, or None.
_Slot = tuple[int, TableCell] | None


def render_table(rows: Sequence[Sequence[TableCell]], budget: TableBudget) -> str:
    """Return the table's lines; a table without any text returns ""."""
    grid = _grid(rows)
    width = max((len(line) for line in grid), default=0)
    for line in grid:
        line.extend([None] * (width - len(line)))
    header_rows = _header_rows(rows)
    if header_rows == len(grid):
        header_rows = 0  # nothing but headers: the headers are the content
    keys, labels = _column_labels(grid[:header_rows], width)
    lines: list[str] = []
    for line in grid[header_rows:]:
        text = _labelled(line, keys, labels) if header_rows else _plain(line)
        if text:
            budget.spend(len(text) + 1)
            lines.append(text)
    if not lines and header_rows:
        # Headers with no rows below them still say something.
        text = _plain(grid[0])
        budget.spend(len(text))
        lines.append(text)
    return "\n".join(lines)


def _grid(rows: Sequence[Sequence[TableCell]]) -> list[list[_Slot]]:
    """Place every cell at each position it covers."""
    grid: list[list[_Slot]] = []
    # Cells reaching into later rows: column -> (slot, rows still to cover).
    carried: dict[int, tuple[tuple[int, TableCell], int]] = {}
    number = 0
    for row in rows:
        line: list[_Slot] = []
        for cell in row:
            while len(line) in carried:
                _place(line, carried[len(line)][0])
            slot = (number, cell)
            number += 1
            remaining = len(rows) if cell.rowspan == 0 else cell.rowspan - 1
            for _ in range(max(cell.colspan, 1)):
                if remaining > 0:
                    carried[len(line)] = (slot, remaining + 1)
                _place(line, slot)
        for column in sorted(c for c in carried if c >= len(line)):
            line.extend([None] * (column - len(line)))
            _place(line, carried[column][0])
        grid.append(line)
        carried = {
            column: (slot, left - 1)
            for column, (slot, left) in carried.items()
            if left > 1
        }
    return grid


def _place(line: list[_Slot], slot: tuple[int, TableCell]) -> None:
    if len(line) >= MAX_TABLE_COLUMNS:
        raise TableTooWide(f"table has more than {MAX_TABLE_COLUMNS} columns")
    line.append(slot)


def _header_rows(rows: Sequence[Sequence[TableCell]]) -> int:
    """Count the leading rows whose own cells are all header cells."""
    count = 0
    for row in rows:
        if not row or not all(cell.header for cell in row):
            break
        count += 1
    return count


def _column_labels(
    header: list[list[_Slot]], width: int
) -> tuple[list[tuple[int, ...]], list[str]]:
    """Return, per column, which header cells label it and their text."""
    keys: list[tuple[int, ...]] = []
    labels: list[str] = []
    for column in range(width):
        slots = _distinct(line[column] for line in header)
        keys.append(tuple(number for number, _ in slots))
        texts = [cell.text for _, cell in slots if cell.text]
        label = VALUE_SEPARATOR.join(texts)[:MAX_LABEL_CHARACTERS].rstrip()
        labels.append(label)
    return keys, labels


def _labelled(line: list[_Slot], keys: list[tuple[int, ...]], labels: list[str]) -> str:
    """Join a row's values, each after the label of the columns it sits in."""
    fields: list[str] = []
    seen: set[int] = set()
    column = 0
    while column < len(line):
        end = column + 1
        if keys[column]:
            while end < len(line) and keys[end] == keys[column]:
                end += 1
        cells = [slot for slot in _distinct(line[column:end]) if slot[0] not in seen]
        seen.update(number for number, _ in cells)
        value = VALUE_SEPARATOR.join(cell.text for _, cell in cells if cell.text)
        if value:
            label = labels[column]
            fields.append(f"{label}{LABEL_SEPARATOR}{value}" if label else value)
        column = end
    return FIELD_SEPARATOR.join(fields)


def _plain(line: list[_Slot]) -> str:
    texts = [cell.text for _, cell in _distinct(line)]
    return CELL_SEPARATOR.join(texts) if any(texts) else ""


def _distinct(slots: Iterable[_Slot]) -> list[tuple[int, TableCell]]:
    """Return the cells in `slots` once each, in order, skipping gaps."""
    seen: set[int] = set()
    cells: list[tuple[int, TableCell]] = []
    for slot in slots:
        if slot is not None and slot[0] not in seen:
            seen.add(slot[0])
            cells.append(slot)
    return cells
