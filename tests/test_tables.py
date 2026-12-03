"""Tests for turning table cells into rows that name their columns."""

import time

import pytest

from knowledge_service.ingestion.parsers.structure import DocumentTooLarge
from knowledge_service.ingestion.parsers.tables import (
    MAX_TABLE_COLUMNS,
    TableBudget,
    TableCell,
    TableTooWide,
    render_table,
    span,
)


def th(text: str, *, rowspan: int = 1, colspan: int = 1) -> TableCell:
    return TableCell(text, header=True, rowspan=rowspan, colspan=colspan)


def td(text: str, *, rowspan: int = 1, colspan: int = 1) -> TableCell:
    return TableCell(text, rowspan=rowspan, colspan=colspan)


def render(rows: list[list[TableCell]]) -> str:
    return render_table(rows, TableBudget())


def test_every_row_names_the_columns_of_its_values() -> None:
    rows = [
        [th("Account"), th("Currency")],
        [td("312"), td("UAH")],
        [td("333"), td("")],
    ]

    assert render(rows) == "Account: 312 · Currency: UAH\nAccount: 333"


def test_a_cell_spanning_rows_fills_every_row_it_covers() -> None:
    rows = [
        [th("Operation"), th("Field"), th("Value")],
        [td("Buy 1", rowspan=3), td("Date"), td("doc.date")],
        [td("Account"), td("doc.account")],
        [td("Currency"), td("doc.currency")],
        [td("Buy 2"), td("Date"), td("doc.paid")],
    ]

    assert render(rows).splitlines() == [
        "Operation: Buy 1 · Field: Date · Value: doc.date",
        "Operation: Buy 1 · Field: Account · Value: doc.account",
        "Operation: Buy 1 · Field: Currency · Value: doc.currency",
        "Operation: Buy 2 · Field: Date · Value: doc.paid",
    ]


def test_columns_under_one_header_cell_share_its_label() -> None:
    rows = [
        [th("Attribute", colspan=2), th("Value")],
        [td("analytics", rowspan=2), td("Cost item"), td("doc.cost")],
        [td("Bank account"), td("doc.bank")],
        [td("Date", colspan=2), td("doc.date")],
    ]

    assert render(rows).splitlines() == [
        "Attribute: analytics / Cost item · Value: doc.cost",
        "Attribute: analytics / Bank account · Value: doc.bank",
        "Attribute: Date · Value: doc.date",
    ]


def test_a_cell_spanning_several_labels_appears_once_in_its_row() -> None:
    rows = [[th("A"), th("B"), th("C")], [td("Accounts"), td("312", colspan=2)]]

    assert render(rows) == "A: Accounts · B: 312"


def test_several_header_rows_join_their_labels() -> None:
    rows = [
        [th("Posting", colspan=2)],
        [th("Debit"), th("Credit")],
        [td("312"), td("333")],
    ]

    assert render(rows) == "Posting / Debit: 312 · Posting / Credit: 333"


def test_a_table_without_header_rows_keeps_plain_rows_filled_down() -> None:
    rows = [[td("a", rowspan=2), td("b")], [td("c")]]

    assert render(rows) == "a | b\na | c"


def test_a_table_of_only_headers_keeps_them() -> None:
    assert render([[th("Tool"), th("Version")]]) == "Tool | Version"


def test_a_table_without_text_renders_nothing() -> None:
    assert render([[td(""), td("")], []]) == ""


def test_rowspan_zero_reaches_the_end_of_the_table() -> None:
    rows = [[th("K"), th("V")], [td("x", rowspan=0), td("1")], [td("2")], [td("3")]]

    assert render(rows).splitlines()[-1] == "K: x · V: 3"


def test_a_huge_rowspan_costs_only_the_rows_that_exist() -> None:
    rows = [[td("x", rowspan=65_534), td("1")], [td("2")]]
    started = time.perf_counter()

    assert render(rows) == "x | 1\nx | 2"
    assert time.perf_counter() - started < 1


def test_a_table_wider_than_the_limit_is_refused() -> None:
    with pytest.raises(TableTooWide):
        render([[td("x", colspan=MAX_TABLE_COLUMNS), td("one too many")]])


def test_repeated_labels_cannot_grow_text_past_the_budget() -> None:
    header = [th("L" * 100) for _ in range(10)]
    rows = [header, *([td("v") for _ in range(10)] for _ in range(100))]

    with pytest.raises(DocumentTooLarge):
        render_table(rows, TableBudget(limit=10_000))


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, 1), ("3", 3), (" 2 ", 2), ("x", 1), ("-1", 1), ("٣", 1), ("999", 64)],
)
def test_spans_are_read_the_forgiving_way_browsers_do(
    value: str | None, expected: int
) -> None:
    assert span(value, limit=64) == expected
