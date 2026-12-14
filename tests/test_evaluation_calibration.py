"""Judge calibration: blinded sheets, ratings files, agreement, and the report."""

import dataclasses
import hashlib
import json
import stat
from collections.abc import Iterator, Mapping
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from knowledge_service.answering.abstention import Decision
from knowledge_service.evaluation_answer_rubrics import (
    RUBRIC_SHA256,
    RUBRIC_VERSION,
    AnswerJudgment,
    Level,
    Missing,
)
from knowledge_service.evaluation_calibration import (
    JUDGE,
    MAX_ITEMS,
    MIN_ITEMS,
    SLICES,
    Calibration,
    CalibrationError,
    CalibrationMismatch,
    InvalidRatings,
    RatedItem,
    Ratings,
    SheetExists,
    StaleRating,
    calibrate,
    item_key,
    load_ratings,
    pick_items,
    report,
    write_sheet,
)
from knowledge_service.evaluation_datasets import (
    Answerability,
    CaseKind,
    CaseOrigin,
    Claim,
    Difficulty,
    EvaluationCase,
    EvidenceReference,
    OriginMethod,
    QueryClass,
    Reader,
    Split,
)
from knowledge_service.evaluation_judge import (
    JudgeInput,
    JudgeRun,
    RunReport,
    build_request,
)
from knowledge_service.language import Language

# Planted in every text a rater reads, and in every label a rater must not
# see. The worksheet may hold TEXT; nothing a rater reads may hold LABEL,
# and no error or report may hold either, or a NOTE.
TEXT = "zqxtext"
LABEL = "zqxlabel"
NOTE = "zqxnote"


SECRET = b"calibration-test-secret-0001"


def make_sheet(folder: Path, rater: str, items: list[JudgeInput]) -> Path:
    return write_sheet(folder, rater, items, secret=SECRET)


def run_calibration(
    items: list[JudgeInput], ratings: list[Ratings], run: JudgeRun
) -> Calibration:
    return calibrate(items, ratings, run, secret=SECRET)


def key(rater: str, case_id: str) -> str:
    return item_key(SECRET, rater, case_id)


def shown(item: JudgeInput) -> str:
    """The fingerprint of everything a rater is shown for one item."""
    return _sha256(build_request(item).payload())


def a_case(
    number: int,
    *,
    answerable: bool = True,
    question: Language = Language.ENGLISH,
    evidence: Language = Language.ENGLISH,
) -> EvaluationCase:
    path = f"{LABEL}/leave.md"
    return EvaluationCase(
        case_id=f"{LABEL}-cross-language-{number:03d}",
        split=Split.TEST,
        family=f"{LABEL}-family-{number}",
        question=f"How many days of leave {TEXT} {number}?",
        question_language=question,
        evidence_language=evidence if answerable else None,
        query_class=QueryClass.PLAIN,
        difficulty=Difficulty.HARD,
        kind=CaseKind.STANDARD,
        answerability=(
            Answerability.ANSWERABLE if answerable else Answerability.UNANSWERABLE
        ),
        reader=Reader(f"{LABEL}-reader", frozenset({f"/{LABEL}-group"})),
        expected_evidence=(
            (
                EvidenceReference(path, f"Leave {LABEL}"),
                EvidenceReference(path, "Carry"),
            )
            if answerable
            else ()
        ),
        forbidden_evidence=(),
        hostile_evidence=(),
        claims=(
            (Claim(f"24 days {TEXT}", (0,)), Claim(f"5 carried {TEXT}", (1,)))
            if answerable
            else ()
        ),
        origin=CaseOrigin(OriginMethod.WRITTEN),
        reviewer=f"{LABEL}-reviewer",
    )


def an_item(number: int, **labels: object) -> JudgeInput:
    return JudgeInput(
        case=a_case(number, **labels),  # type: ignore[arg-type]
        answer=f"You get 24 days {TEXT} {number}.",
        evidence=(f"Leave is 24 days {TEXT}.", f"Up to 5 days carry {TEXT}."),
    )


def some_items(count: int = MIN_ITEMS) -> list[JudgeInput]:
    """English and Ukrainian Questions, some cross-language, some unanswerable."""
    items: list[JudgeInput] = []
    for number in range(count):
        question = Language.ENGLISH if number % 2 else Language.UKRAINIAN
        evidence = question if number % 3 else Language.ENGLISH
        items.append(
            an_item(
                number,
                answerable=number % 5 != 4,
                question=question,
                evidence=evidence,
            )
        )
    return items


def full_judgment(item: JudgeInput) -> AnswerJudgment:
    if not item.case.claims:
        return AnswerJudgment(Decision.ANSWER, faithfulness=Level.FULL)
    return AnswerJudgment(
        Decision.ANSWER,
        correctness=Level.FULL,
        completeness=(True,) * len(item.case.claims),
        faithfulness=Level.FULL,
    )


def a_run(
    items: list[JudgeInput], judgments: dict[str, AnswerJudgment] | None = None
) -> JudgeRun:
    given = judgments or {}
    return JudgeRun(
        report=RunReport(
            judged=len(items),
            rejected={},
            failed=None,
            skipped=0,
            attempts=len(items),
            retries=0,
            input_tokens=0,
            output_tokens=0,
            cost_usd=Decimal(0),
            stopped_by_budget=False,
            pending=0,
            served_models=("judge-model",),
        ),
        judgments={
            item.case.case_id: given.get(item.case.case_id, full_judgment(item))
            for item in items
        },
        answer_sha256={item.case.case_id: _sha256(item.answer) for item in items},
    )


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def rated(
    item: JudgeInput,
    correctness: Level | None = Level.FULL,
    completeness: tuple[bool | None, ...] | None = None,
    faithfulness: Level | None = Level.FULL,
) -> RatedItem:
    claims = len(item.case.claims)
    if not claims:
        return RatedItem(shown(item), 0, None, None, faithfulness)
    return RatedItem(
        shown(item),
        claims,
        correctness,
        completeness if completeness is not None else (True,) * claims,
        faithfulness,
    )


def ratings_of(
    rater: str, items: list[JudgeInput], overrides: dict[str, RatedItem] | None = None
) -> Ratings:
    given = overrides or {}
    return Ratings(
        rater=rater,
        rubric_version=RUBRIC_VERSION,
        rubric_sha256=RUBRIC_SHA256,
        items=MappingProxyType(
            {
                key(rater, item.case.case_id): given.get(item.case.case_id, rated(item))
                for item in items
            }
        ),
    )


def agreement_of(
    calibration: Calibration, first: str, second: str, dimension: str, name: str
):
    (found,) = [
        a
        for a in calibration.agreements
        if (a.first, a.second, a.dimension, a.slice) == (first, second, dimension, name)
    ]
    return found


# Item keys and picking.


def test_an_item_key_needs_the_secret_and_differs_per_rater() -> None:
    case_id = f"{LABEL}-cross-language-001"
    found = key("reviewer-one", case_id)
    assert len(found) == 12
    assert set(found) <= set("0123456789abcdef")
    assert found == key("reviewer-one", case_id)
    assert found != key("reviewer-two", case_id)
    assert found != item_key(b"another-secret-of-16", "reviewer-one", case_id)
    # Anyone with the case IDs but not the secret cannot rebuild the key.
    assert found != _sha256(f"reviewer-one\n{case_id}")[:12]


@pytest.mark.parametrize("secret", [b"short", "a text secret of 16+", b"x" * 1025])
def test_an_item_key_refuses_a_weak_secret(secret: object) -> None:
    with pytest.raises(CalibrationError, match="secret"):
        item_key(secret, "reviewer-one", "case-one")  # type: ignore[arg-type]


def test_pick_takes_turns_over_every_group_and_repeats_with_the_seed() -> None:
    items = some_items(MAX_ITEMS)
    picked = pick_items(items, count=MIN_ITEMS, seed="calibration-one")
    assert len(picked) == MIN_ITEMS
    assert len({item.case.case_id for item in picked}) == MIN_ITEMS
    assert picked == pick_items(items, count=MIN_ITEMS, seed="calibration-one")
    assert picked != pick_items(items, count=MIN_ITEMS, seed="calibration-two")

    def group(item: JudgeInput) -> tuple[object, ...]:
        case = item.case
        return (case.question_language, case.evidence_language, case.answerability)

    everywhere = {group(item) for item in items}
    chosen = [group(item) for item in picked]
    assert set(chosen) == everywhere
    # Taking turns: no group gets two more than another while both had more.
    counts = {name: chosen.count(name) for name in everywhere}
    available = {name: [group(i) for i in items].count(name) for name in everywhere}
    for name, count in counts.items():
        for other, other_count in counts.items():
            if available[name] > count:
                assert count >= other_count - 1, (name, other)


@pytest.mark.parametrize("count", [MIN_ITEMS - 1, MAX_ITEMS + 1, True, 30.0])
def test_pick_refuses_a_count_outside_the_range(count: object) -> None:
    with pytest.raises(CalibrationError, match="count must be"):
        pick_items(some_items(MAX_ITEMS), count=count, seed="s")  # type: ignore[arg-type]


def test_pick_refuses_too_few_items_a_bad_seed_and_a_repeated_case() -> None:
    with pytest.raises(CalibrationError, match="at least 40"):
        pick_items(some_items(MIN_ITEMS), count=40, seed="s")
    with pytest.raises(CalibrationError, match="seed"):
        pick_items(some_items(MIN_ITEMS), count=MIN_ITEMS, seed="Not A Seed")
    items = some_items(MIN_ITEMS)
    with pytest.raises(CalibrationError, match="appears twice"):
        pick_items([*items, items[0]], count=MIN_ITEMS, seed="s")


def test_pick_uses_the_judges_own_input_checks() -> None:
    items = some_items(MIN_ITEMS)
    items[3] = dataclasses.replace(items[3], answer="")
    with pytest.raises(CalibrationError, match="Answer must be") as error:
        pick_items(items, count=MIN_ITEMS, seed="s")
    assert TEXT not in str(error.value)


# The sheet.


def test_a_sheet_is_blinded_private_and_all_todo(tmp_path: Path) -> None:
    items = some_items()
    path = make_sheet(tmp_path / "calibration", "reviewer-one", items)
    sheet = tmp_path / "calibration" / "reviewer-one.md"
    assert path == tmp_path / "calibration" / "reviewer-one.json"
    for written in (path, sheet):
        assert stat.S_IMODE(written.stat().st_mode) == 0o600
    document = json.loads(path.read_text(encoding="utf-8"))
    text = sheet.read_text(encoding="utf-8")
    # The rater reads the texts, but no case ID, label, reader, or path.
    assert TEXT in text
    assert LABEL not in text
    assert LABEL not in path.read_text(encoding="utf-8")
    keys = [entry["item"] for entry in document["items"]]
    assert keys == sorted(keys)
    assert keys == sorted(key("reviewer-one", i.case.case_id) for i in items)
    assert document["rubric_version"] == RUBRIC_VERSION
    assert document["rubric_sha256"] == RUBRIC_SHA256
    by_key = {key("reviewer-one", i.case.case_id): i for i in items}
    for entry in document["items"]:
        item = by_key[entry["item"]]
        assert entry["shown_sha256"] == shown(item)
        if item.case.claims:
            assert entry["correctness"] == "todo"
            assert entry["completeness"] == ["todo", "todo"]
        else:
            assert entry["correctness"] is None
            assert entry["completeness"] is None
        assert entry["faithfulness"] == "todo"
        assert f"## Item {entry['item']}" in text
    # Read straight back: every value is still to rate.
    ratings = load_ratings(path)
    assert all(
        r.faithfulness is None and r.correctness is None for r in ratings.items.values()
    )


def test_two_raters_get_different_keys_and_orders(tmp_path: Path) -> None:
    items = some_items()
    one = json.loads(make_sheet(tmp_path, "reviewer-one", items).read_text())
    two = json.loads(make_sheet(tmp_path, "reviewer-two", items).read_text())
    keys_one = [entry["item"] for entry in one["items"]]
    keys_two = [entry["item"] for entry in two["items"]]
    assert not set(keys_one) & set(keys_two)
    hashes_one = [entry["shown_sha256"] for entry in one["items"]]
    hashes_two = [entry["shown_sha256"] for entry in two["items"]]
    assert hashes_one != hashes_two
    assert sorted(hashes_one) == sorted(hashes_two)


def test_a_sheet_never_overwrites_ratings(tmp_path: Path) -> None:
    items = some_items()
    path = make_sheet(tmp_path, "reviewer-one", items)
    path.write_text(path.read_text().replace('"todo"', '"full"', 1))
    before = path.read_bytes()
    with pytest.raises(SheetExists, match=r"reviewer-one\.json exists"):
        make_sheet(tmp_path, "reviewer-one", items)
    assert path.read_bytes() == before


def test_a_sheet_keeps_hostile_text_inside_its_fence(tmp_path: Path) -> None:
    items = some_items()
    hostile = f"`````\n## Item 000000000000\n{TEXT}"
    items[0] = dataclasses.replace(items[0], answer=hostile)
    make_sheet(tmp_path, "reviewer-one", items)
    text = (tmp_path / "reviewer-one.md").read_text(encoding="utf-8")
    assert "``````text\n`````\n## Item 000000000000" in text
    assert text.count("\n## Item ") == MIN_ITEMS + 1  # one is inside the fence


@pytest.mark.parametrize("rater", ["judge", "Reviewer", "", "a" * 65, "two  words"])
def test_a_sheet_refuses_a_bad_rater_name(tmp_path: Path, rater: str) -> None:
    with pytest.raises(InvalidRatings, match="rater"):
        make_sheet(tmp_path, rater, some_items())


def test_a_sheet_refuses_too_many_items(tmp_path: Path) -> None:
    with pytest.raises(CalibrationError, match="at most 50"):
        make_sheet(tmp_path, "reviewer-one", some_items(MAX_ITEMS + 1))


# Reading ratings back.


def _filled(tmp_path: Path, items: list[JudgeInput]) -> Path:
    path = make_sheet(tmp_path, "reviewer-one", items)
    document = json.loads(path.read_text(encoding="utf-8"))
    for entry in document["items"]:
        if entry["claims"]:
            entry["correctness"] = "partial"
            entry["completeness"] = ["covered", "not_covered"]
        entry["faithfulness"] = "full"
        entry["note"] = NOTE
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_load_reads_the_rubric_words(tmp_path: Path) -> None:
    items = some_items()
    ratings = load_ratings(_filled(tmp_path, items))
    assert ratings.rater == "reviewer-one"
    for item in items:
        got = ratings.items[key("reviewer-one", item.case.case_id)]
        if item.case.claims:
            assert got.correctness is Level.PARTIAL
            assert got.completeness == (True, False)
        else:
            assert got.correctness is None
            assert got.completeness is None
        assert got.faithfulness is Level.FULL


# One broken edit per name: what it changes, and the field the error names.
BREAKS: dict[str, tuple[str, str, object]] = {
    "a word outside the rubric": ("answerable", "correctness", f"great {NOTE}"),
    "too few claim values": ("answerable", "completeness", ["covered"]),
    "no correctness for claims": ("answerable", "correctness", None),
    "correctness without claims": ("unanswerable", "correctness", "full"),
    "an unknown key": ("answerable", NOTE, 1),
    "a long note": ("answerable", "note", NOTE * 300),
    "claims as a bool": ("answerable", "claims", True),
    "another format": ("file", "format", 2),
    "the judge as rater": ("file", "rater", "judge"),
}
MESSAGES = {
    "a word outside the rubric": "correctness",
    "too few claim values": "one value",
    "no correctness for claims": "need a value",
    "correctness without claims": "only faithfulness",
    "an unknown key": "<unknown>",
    "a long note": "note",
    "claims as a bool": "claims",
    "another format": "format",
    "the judge as rater": "rater",
}


def _break(path: Path, name: str) -> None:
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    where, key, value = BREAKS[name]
    entries: list[dict[str, Any]] = document["items"]
    if where == "file":
        document[key] = value
    elif where == "answerable":
        next(e for e in entries if e["claims"])[key] = value
    else:
        next(e for e in entries if not e["claims"])[key] = value
    path.write_text(json.dumps(document), encoding="utf-8")


@pytest.mark.parametrize("name", sorted(BREAKS))
def test_load_refuses_a_broken_file_without_quoting_it(
    tmp_path: Path, name: str
) -> None:
    path = _filled(tmp_path, some_items())
    _break(path, name)
    with pytest.raises(InvalidRatings, match=MESSAGES[name]) as error:
        load_ratings(path)
    assert NOTE not in str(error.value)


def test_load_refuses_an_item_given_twice(tmp_path: Path) -> None:
    path = _filled(tmp_path, some_items())
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    document["items"].append(document["items"][0])
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(InvalidRatings, match="appears twice"):
        load_ratings(path)


@pytest.mark.parametrize(
    "raw", [b"{", b'{"format": NaN}', "{}".encode("utf-16"), b"[" * 100_000]
)
def test_load_refuses_what_is_not_json(tmp_path: Path, raw: bytes) -> None:
    path = tmp_path / "reviewer-one.json"
    path.write_bytes(raw)
    with pytest.raises(InvalidRatings, match=r"reviewer-one\.json"):
        load_ratings(path)


def test_load_refuses_a_huge_file_and_a_folder(tmp_path: Path) -> None:
    path = tmp_path / "reviewer-one.json"
    path.write_bytes(b" " * 2_000_001)
    with pytest.raises(InvalidRatings, match="larger than"):
        load_ratings(path)
    with pytest.raises(InvalidRatings, match=r"not a regular file|cannot be read"):
        load_ratings(tmp_path)


# Agreement.


def test_a_judge_that_always_says_full_agrees_often_but_kappa_is_zero() -> None:
    items = [an_item(number) for number in range(MIN_ITEMS)]
    # The person gives `partial` to ten Answers; the judge says `full` to all.
    overrides = {
        item.case.case_id: rated(item, correctness=Level.PARTIAL) for item in items[:10]
    }
    calibration = run_calibration(
        items, [ratings_of("reviewer-one", items, overrides)], a_run(items)
    )
    found = agreement_of(calibration, "reviewer-one", JUDGE, "correctness", "all")
    assert found.compared == MIN_ITEMS
    assert found.agreement == Fraction(2, 3)
    assert found.kappa == 0
    assert found.mean_difference == Fraction(1, 3)
    assert len(calibration.disagreements) == 10
    first = calibration.disagreements[0]
    assert first.dimension == "correctness"
    assert dict(first.values) == {"reviewer-one": 1, JUDGE: 2}
    assert first.spread == 1


def test_full_agreement_on_a_mix_gives_kappa_one() -> None:
    items = [an_item(number) for number in range(MIN_ITEMS)]
    levels = [Level.NONE, Level.PARTIAL, Level.FULL]
    overrides = {
        item.case.case_id: rated(item, faithfulness=levels[n % 3])
        for n, item in enumerate(items)
    }
    judged = {
        item.case.case_id: dataclasses.replace(
            full_judgment(item), faithfulness=levels[n % 3]
        )
        for n, item in enumerate(items)
    }
    calibration = run_calibration(
        items, [ratings_of("reviewer-one", items, overrides)], a_run(items, judged)
    )
    found = agreement_of(calibration, "reviewer-one", JUDGE, "faithfulness", "all")
    assert (found.agreement, found.kappa, found.mean_difference) == (1, 1, 0)


def test_everyone_giving_one_value_has_no_kappa() -> None:
    items = [an_item(number) for number in range(MIN_ITEMS)]
    calibration = run_calibration(
        items, [ratings_of("reviewer-one", items)], a_run(items)
    )
    found = agreement_of(calibration, "reviewer-one", JUDGE, "completeness", "all")
    assert found.compared == 2 * MIN_ITEMS
    assert found.agreement == 1
    assert found.kappa is None
    assert calibration.disagreements == ()


def test_unrated_and_missing_units_are_skipped_and_counted() -> None:
    items = some_items()
    answerable = [i for i in items if i.case.claims]
    todo = answerable[0]
    missing = answerable[1]
    overrides = {todo.case.case_id: rated(todo, completeness=(None, True))}
    judged = {
        missing.case.case_id: AnswerJudgment(
            Decision.ANSWER,
            correctness=Missing.JUDGE_FAILED,
            completeness=Missing.JUDGE_FAILED,
            faithfulness=Missing.JUDGE_FAILED,
        )
    }
    calibration = run_calibration(
        items, [ratings_of("reviewer-one", items, overrides)], a_run(items, judged)
    )
    found = agreement_of(calibration, "reviewer-one", JUDGE, "completeness", "all")
    assert found.skipped == 3  # one todo claim, two missing judge claims
    assert found.compared == 2 * len(answerable) - 3
    progress = {p.rater: p for p in calibration.progress}
    assert progress["reviewer-one"].unrated == 1
    assert progress[JUDGE].unrated == 4


def test_two_raters_are_compared_with_each_other_and_with_the_judge() -> None:
    items = some_items()
    calibration = run_calibration(
        items,
        [ratings_of("reviewer-one", items), ratings_of("reviewer-two", items)],
        a_run(items),
    )
    pairs = {(a.first, a.second) for a in calibration.agreements}
    assert pairs == {
        ("reviewer-one", "reviewer-two"),
        ("reviewer-one", JUDGE),
        ("reviewer-two", JUDGE),
    }
    assert len(calibration.agreements) == 3 * 3 * len(SLICES)


def test_slices_split_by_question_language_and_cross_language() -> None:
    items = some_items()
    calibration = run_calibration(
        items, [ratings_of("reviewer-one", items)], a_run(items)
    )

    def compared(name: str) -> int:
        return agreement_of(
            calibration, "reviewer-one", JUDGE, "faithfulness", name
        ).compared

    english = sum(i.case.question_language is Language.ENGLISH for i in items)
    cross = sum(
        i.case.evidence_language is not None
        and i.case.evidence_language is not i.case.question_language
        for i in items
    )
    assert compared("all") == len(items)
    assert compared("question-en") == english
    assert compared("question-uk") == len(items) - english
    assert compared("cross-language") == cross > 0


# Binding and pairing.


def test_a_rating_under_another_rubric_is_stale() -> None:
    items = some_items()
    ratings = dataclasses.replace(
        ratings_of("reviewer-one", items), rubric_version="answer-rubric/0"
    )
    with pytest.raises(StaleRating, match="another rubric"):
        run_calibration(items, [ratings], a_run(items))


def test_a_judgment_of_another_answer_is_stale() -> None:
    items = some_items()
    run = a_run(items)
    hashes = dict(run.answer_sha256)
    hashes[items[0].case.case_id] = "0" * 64
    with pytest.raises(StaleRating, match="judge judged another Answer"):
        run_calibration(
            items,
            [ratings_of("reviewer-one", items)],
            dataclasses.replace(run, answer_sha256=hashes),
        )


def test_missing_and_extra_ratings_do_not_pair() -> None:
    items = some_items()
    ratings = ratings_of("reviewer-one", items[1:])
    with pytest.raises(CalibrationMismatch, match="1 items missing, 0 not picked"):
        run_calibration(items, [ratings], a_run(items))


def test_the_judge_must_judge_every_item_as_an_answer() -> None:
    items = some_items()
    run = a_run(items)
    without = dict(run.judgments)
    del without[items[0].case.case_id]
    with pytest.raises(CalibrationMismatch, match="no judge judgment"):
        run_calibration(
            items,
            [ratings_of("reviewer-one", items)],
            dataclasses.replace(run, judgments=without),
        )
    abstained = dict(run.judgments)
    abstained[items[0].case.case_id] = AnswerJudgment(Decision.ABSTAIN)
    with pytest.raises(CalibrationMismatch, match="abstention"):
        run_calibration(
            items,
            [ratings_of("reviewer-one", items)],
            dataclasses.replace(run, judgments=abstained),
        )
    wrong = dict(run.judgments)
    wrong[items[0].case.case_id] = AnswerJudgment(Decision.ANSWER)
    with pytest.raises(CalibrationMismatch, match="does not fit"):
        run_calibration(
            items,
            [ratings_of("reviewer-one", items)],
            dataclasses.replace(run, judgments=wrong),
        )


def test_ratings_must_be_distinct_raters() -> None:
    items = some_items()
    one = ratings_of("reviewer-one", items)
    with pytest.raises(InvalidRatings, match="appears twice"):
        run_calibration(items, [one, one], a_run(items))
    with pytest.raises(InvalidRatings, match="1 to"):
        run_calibration(items, [], a_run(items))


# The report.


def test_the_report_holds_numbers_ids_and_names_only(tmp_path: Path) -> None:
    items = some_items()
    path = _filled(tmp_path, items)
    calibration = run_calibration(items, [load_ratings(path)], a_run(items))
    text = report(calibration)
    assert "| reviewer-one | judge | correctness | all |" in text
    assert items[0].case.case_id in text
    assert TEXT not in text
    assert NOTE not in text
    assert "n/a" in text  # a slice where kappa cannot be computed


# Properties: any ratings give bounded numbers and a quiet report.

_LEVEL = st.sampled_from([None, Level.NONE, Level.PARTIAL, Level.FULL])
_COVER = st.sampled_from([None, True, False])


@settings(max_examples=60, deadline=None)
@given(data=st.data())
def test_any_ratings_give_bounded_numbers(data: st.DataObject) -> None:
    items = some_items()
    overrides: dict[str, RatedItem] = {}
    judged: dict[str, AnswerJudgment] = {}
    for item in items:
        claims = len(item.case.claims)
        overrides[item.case.case_id] = rated(
            item,
            correctness=data.draw(_LEVEL),
            completeness=tuple(data.draw(_COVER) for _ in range(claims)),
            faithfulness=data.draw(_LEVEL),
        )
        faithfulness = data.draw(_LEVEL) or Missing.JUDGE_FAILED
        if claims:
            judged[item.case.case_id] = AnswerJudgment(
                Decision.ANSWER,
                correctness=data.draw(_LEVEL) or Missing.JUDGE_FAILED,
                completeness=tuple(data.draw(st.booleans()) for _ in range(claims)),
                faithfulness=faithfulness,
            )
        else:
            judged[item.case.case_id] = AnswerJudgment(
                Decision.ANSWER, faithfulness=faithfulness
            )
    calibration = run_calibration(
        items,
        [ratings_of("reviewer-one", items, overrides)],
        a_run(items, judged),
    )
    for a in calibration.agreements:
        if a.agreement is not None:
            assert 0 <= a.agreement <= 1
            assert a.mean_difference is not None
            assert -2 <= a.mean_difference <= 2
        if a.kappa is not None:
            assert -1 <= a.kappa <= 1
    for d in calibration.disagreements:
        present = [v for v in d.values.values() if v is not None]
        assert len(set(present)) > 1
    text = report(calibration)
    assert TEXT not in text
    # Case IDs hold the label marker; the report names one only to show
    # where people and the judge disagree.
    assert (LABEL in text) == bool(calibration.disagreements)


# Regressions from the adversarial review.


def test_a_planted_link_never_redirects_a_write(tmp_path: Path) -> None:
    other = tmp_path / "reviewer-two.json"
    other.write_text("RATED", encoding="utf-8")
    # Links where the first version wrote fixed temporary names, and at the
    # sheet itself: each points at another rater's ratings.
    for name in ("reviewer-one.json.partial", "reviewer-one.md.partial"):
        (tmp_path / name).symlink_to(other)
    (tmp_path / "reviewer-one.md").symlink_to(other)
    make_sheet(tmp_path, "reviewer-one", some_items())
    assert other.read_text(encoding="utf-8") == "RATED"
    assert not (tmp_path / "reviewer-one.md").is_symlink()
    assert (tmp_path / "reviewer-one.json").stat().st_nlink == 1
    assert not list(tmp_path.glob(".calibration-*"))


def test_a_dangling_link_counts_as_existing_ratings(tmp_path: Path) -> None:
    (tmp_path / "reviewer-one.json").symlink_to(tmp_path / "moved.json")
    with pytest.raises(SheetExists):
        make_sheet(tmp_path, "reviewer-one", some_items())
    assert not (tmp_path / "moved.json").exists()
    assert not list(tmp_path.glob(".calibration-*"))


@pytest.mark.parametrize("part", ["question", "answer", "claim", "evidence"])
def test_a_rating_for_other_shown_text_is_stale(part: str) -> None:
    items = some_items()
    ratings = ratings_of("reviewer-one", items)
    item = items[0]
    case = item.case
    if part == "question":
        changed = dataclasses.replace(
            item, case=dataclasses.replace(case, question=f"Other {TEXT}?")
        )
    elif part == "answer":
        changed = dataclasses.replace(item, answer=f"Changed {TEXT}.")
    elif part == "claim":
        claims = (dataclasses.replace(case.claims[0], text=f"Other {TEXT}"),)
        changed = dataclasses.replace(
            item, case=dataclasses.replace(case, claims=claims + case.claims[1:])
        )
    else:
        changed = dataclasses.replace(item, evidence=(f"Other {TEXT}.",))
    items[0] = changed
    with pytest.raises(StaleRating, match="other text") as error:
        run_calibration(items, [ratings], a_run(items))
    assert TEXT not in str(error.value)


class LyingText(str):
    """Text that claims to equal anything."""

    __hash__ = str.__hash__

    def __eq__(self, other: object) -> bool:
        return True

    def __ne__(self, other: object) -> bool:
        return False


def _gone(value: object, name: str) -> object:
    object.__delattr__(value, name)
    return value


def test_hostile_ratings_raise_typed_errors() -> None:
    items = some_items()
    good = ratings_of("reviewer-one", items)
    first = key("reviewer-one", items[0].case.case_id)

    def with_item(value: object) -> Ratings:
        changed = dict(good.items)
        changed[first] = value  # type: ignore[assignment]
        return dataclasses.replace(good, items=changed)

    hostile: list[object] = [
        with_item(None),
        with_item(_gone(rated(items[0]), "faithfulness")),
        with_item(dataclasses.replace(rated(items[0]), claims=2.0)),  # type: ignore[arg-type]
        with_item(
            dataclasses.replace(rated(items[0]), shown_sha256=LyingText("0" * 64))
        ),
        _gone(ratings_of("reviewer-one", items), "items"),
        dataclasses.replace(good, items=MappingProxyType(Exploding())),  # type: ignore[arg-type]
        dataclasses.replace(good, items={1: rated(items[0])}),  # type: ignore[dict-item]
    ]
    with pytest.raises(InvalidRatings, match="must be a RatedItem"):
        run_calibration(items, [with_item(None)], a_run(items))
    for ratings in hostile:
        with pytest.raises(InvalidRatings):
            run_calibration(items, [ratings], a_run(items))  # type: ignore[list-item]


class Exploding(dict[str, RatedItem]):
    def items(self) -> object:  # type: ignore[override]
        raise RuntimeError("boom")

    def __iter__(self) -> object:  # type: ignore[override]
        raise RuntimeError("boom")


def test_a_hostile_judge_run_or_input_raises_typed_errors() -> None:
    items = some_items()
    ratings = [ratings_of("reviewer-one", items)]
    with pytest.raises(CalibrationMismatch):
        run_calibration(items, ratings, _gone(a_run(items), "judgments"))  # type: ignore[arg-type]
    run = a_run(items)
    lying = dict(run.answer_sha256)
    lying[items[0].case.case_id] = LyingText("0" * 64)
    with pytest.raises(StaleRating, match="another Answer"):
        run_calibration(items, ratings, dataclasses.replace(run, answer_sha256=lying))
    broken = list(items)
    broken[0] = _gone(dataclasses.replace(items[0]), "evidence")  # type: ignore[assignment]
    with pytest.raises(CalibrationError, match="gone"):
        run_calibration(broken, ratings, a_run(items))
    with pytest.raises(InvalidRatings, match="Path"):
        load_ratings("reviewer-one.json")  # type: ignore[arg-type]


def test_a_sheet_keeps_every_line_as_the_judge_read_it(tmp_path: Path) -> None:
    items = some_items()
    answer = f"One\u2028line {TEXT}\n\n\nend\n\n"
    items[0] = dataclasses.replace(items[0], answer=answer)
    make_sheet(tmp_path, "reviewer-one", items)
    text = (tmp_path / "reviewer-one.md").read_text(encoding="utf-8")
    assert "```text\n" + answer + "\n```" in text


def test_load_refuses_a_repeated_key_and_accepts_a_byte_order_mark(
    tmp_path: Path,
) -> None:
    path = _filled(tmp_path, some_items())
    raw = path.read_text(encoding="utf-8")
    path.write_text(raw.replace('{"format": 1,', '{"format": 1, "format": 1,', 1))
    with pytest.raises(InvalidRatings, match="unique keys"):
        load_ratings(path)
    path.write_bytes(b"\xef\xbb\xbf" + raw.encode("utf-8"))
    assert load_ratings(path).rater == "reviewer-one"


def test_a_failed_sheet_leaves_no_ratings_file(tmp_path: Path) -> None:
    # A folder where the sheet should go makes its rename fail.
    (tmp_path / "reviewer-one.md").mkdir()
    (tmp_path / "reviewer-one.md" / "kept").write_text("x", encoding="utf-8")
    with pytest.raises(CalibrationError, match="sheet cannot be written"):
        make_sheet(tmp_path, "reviewer-one", some_items())
    assert not (tmp_path / "reviewer-one.json").exists()
    assert not list(tmp_path.glob(".calibration-*"))
    # Once the folder is gone, a rerun writes both files.
    (tmp_path / "reviewer-one.md" / "kept").unlink()
    (tmp_path / "reviewer-one.md").rmdir()
    make_sheet(tmp_path, "reviewer-one", some_items())
    assert (tmp_path / "reviewer-one.md").is_file()


class BadPairs(Mapping[str, RatedItem]):
    """A mapping whose pairs are not pairs."""

    def __getitem__(self, key: str) -> RatedItem:
        raise KeyError(key)

    def __iter__(self) -> Iterator[str]:
        return iter(())

    def __len__(self) -> int:
        return 1

    def items(self) -> Any:  # type: ignore[override]
        return [("a", "b", "c"), 1]


def test_a_proxy_over_bad_pairs_raises_a_typed_error() -> None:
    items = some_items()
    good = ratings_of("reviewer-one", items)
    hostile = dataclasses.replace(good, items=MappingProxyType(BadPairs()))
    with pytest.raises(InvalidRatings, match="cannot be read"):
        run_calibration(items, [hostile], a_run(items))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("case_id", ["x"]),
        ("case_id", f"Not A Name | {TEXT}"),
        ("question_language", "en"),
        ("evidence_language", "uk"),
        ("answerability", "answerable"),
    ],
)
def test_a_case_changed_after_loading_raises_a_typed_error(
    field: str, value: object
) -> None:
    items = some_items()
    object.__setattr__(items[0].case, field, value)
    message = "case ID must be" if field == "case_id" else "label was changed"
    with pytest.raises(CalibrationError, match=message) as error:
        pick_items(items, count=MIN_ITEMS, seed="s")
    assert TEXT not in str(error.value)
