"""Calibrate the answer judge against blinded human ratings.

M10-T09's judge gives every Answer its levels, but a judge score is
evidence, not truth. This module measures how often the judge agrees with
people, and how often people agree with each other, on the same Answers.

The workflow has four moves, and only the third is a person's:

1. **Pick** (`pick_items`). A fixed seed picks 30 to 50 judged Answers,
   taking turns over question language, evidence language, and
   answerability.
2. **Sheet** (`write_sheet`). Each rater gets a ratings file with every
   value set to `todo`, and a worksheet showing each Answer exactly as the
   judge read it.
3. **Rate.** The person replaces every `todo` with a word of the rubric.
4. **Calibrate** (`calibrate`, `report`). Ratings and the judge's
   judgments become agreement, bias, and a list of disagreements.

What a caller can rely on:

- **Blinded.** A worksheet shows the Question, the Answer, the numbered
  expected claims, and the numbered Evidence texts, nothing else: no case
  ID, label, judge level, or other rater's value. An item is named by a
  key made from a secret, the rater, and the case ID. Without the secret,
  nobody can tell which case a key names, and two raters see different
  keys in a different order.
- **Bound to what was shown and to the rubric.** Every rated item stores
  the SHA-256 of everything its rater was shown, and the ratings file
  stores the rubric version and fingerprint. A rating made for another
  Question, Answer, claim, Evidence, or rubric raises `StaleRating`, so it
  never joins the numbers quietly. A judgment is bound to its Answer.
- **The judge's units.** A person rates exactly what the judge rates:
  correctness, one coverage per expected claim, and faithfulness; an
  Answer to an unanswerable case gets faithfulness only.
- **Not rated is not agreement.** A `todo` value or a judge's `Missing`
  leaves that unit out of a pair's numbers, and is counted as skipped.
- **Chance-corrected and exact.** Each pair gets raw agreement, Cohen's
  kappa, and the mean difference in levels, all as `Fraction`. A number
  that cannot be computed is None, never 0.
- **Ratings are never overwritten.** A sheet is written only when the
  rater has no ratings file, through a fresh temporary file, readable by
  its owner only.
- **Typed and quiet.** Bad input raises a `CalibrationError`. Errors and
  the report hold case IDs, item keys, rater names, dimensions, and
  numbers, never a Question, Answer, claim, Evidence text, or a note.
"""

import contextlib
import hashlib
import hmac
import json
import os
import re
import stat
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from types import MappingProxyType
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from knowledge_service.answering.abstention import Decision
from knowledge_service.evaluation_answer_rubrics import (
    RUBRIC,
    RUBRIC_SHA256,
    RUBRIC_VERSION,
    AnswerJudgment,
    AnswerScoringError,
    Level,
    Missing,
    score_answer,
)
from knowledge_service.evaluation_datasets import MAX_CLAIMS, Answerability
from knowledge_service.evaluation_judge import (
    JudgeInput,
    JudgeRefused,
    JudgeRun,
    build_request,
)
from knowledge_service.language import Language

CALIBRATION_FORMAT = 1
MIN_ITEMS = 30
MAX_ITEMS = 50
MAX_RATERS = 5
MIN_SECRET_BYTES = 16
MAX_SECRET_BYTES = 1_024
MAX_NOTE_CHARACTERS = 2_000
MAX_RATINGS_FILE_BYTES = 2_000_000
JUDGE = "judge"
TODO = "todo"
DIMENSIONS = ("correctness", "completeness", "faithfulness")
SLICES = ("all", "question-en", "question-uk", "cross-language")

_KEY_CHARACTERS = 12
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_LEVELS = {"none": Level.NONE, "partial": Level.PARTIAL, "full": Level.FULL}
_COVERED = {"not_covered": False, "covered": True}


class CalibrationError(ValueError):
    """Items, ratings, or judgments cannot be calibrated."""


class InvalidRatings(CalibrationError):
    """A ratings file or `Ratings` value breaks a rule."""


class StaleRating(CalibrationError):
    """A rating or judgment was made for another text or rubric."""


class CalibrationMismatch(CalibrationError):
    """The items, ratings, and judgments do not pair up one to one."""


class SheetExists(CalibrationError):
    """The rater already has a ratings file; it is never overwritten."""


@dataclass(frozen=True, slots=True)
class RatedItem:
    """What a person gave one item.

    `shown_sha256` fingerprints everything the rater was shown. In a
    dimension that applies, None means `todo`; correctness and completeness
    are None when the item has no claims.
    """

    shown_sha256: str
    claims: int
    correctness: Level | None
    completeness: tuple[bool | None, ...] | None
    faithfulness: Level | None


@dataclass(frozen=True, slots=True)
class Ratings:
    """One rater's ratings, keyed by item key, as `load_ratings` reads them."""

    rater: str
    rubric_version: str
    rubric_sha256: str
    items: Mapping[str, RatedItem]


@dataclass(frozen=True, slots=True)
class Progress:
    """How many units a rater (or the judge) gave a value, and how many not."""

    rater: str
    rated: int
    unrated: int


@dataclass(frozen=True, slots=True)
class Agreement:
    """How two raters agree on one dimension over one slice.

    `compared` counts the units both rated; `skipped` the units of the
    slice that at least one left unrated. `mean_difference` is the second
    rater's value minus the first's, in levels: above 0 means the second
    is more lenient. Each number is None when nothing was compared, and
    `kappa` is also None when chance alone predicts full agreement.
    """

    first: str
    second: str
    dimension: str
    slice: str
    compared: int
    skipped: int
    agreement: Fraction | None
    kappa: Fraction | None
    mean_difference: Fraction | None


@dataclass(frozen=True, slots=True)
class Disagreement:
    """One unit whose raters gave different values.

    `values` holds every rater's value, the judge's under `JUDGE`; None
    means unrated. `spread` is the highest value minus the lowest.
    """

    case_id: str
    dimension: str
    claim: int | None
    values: Mapping[str, int | None]
    spread: int


@dataclass(frozen=True, slots=True)
class Calibration:
    """Agreement between every pair of raters and the judge, and where they differ."""

    rubric_version: str
    rubric_sha256: str
    items: int
    raters: tuple[str, ...]
    progress: tuple[Progress, ...]
    agreements: tuple[Agreement, ...]
    disagreements: tuple[Disagreement, ...]


def item_key(secret: bytes, rater: str, case_id: str) -> str:
    """The name one rater sees for one case; without the secret it names nothing."""
    _check_secret(secret)
    message = f"{rater}\n{case_id}".encode()
    return hmac.new(secret, message, hashlib.sha256).hexdigest()[:_KEY_CHARACTERS]


# 1. Pick.


@dataclass(frozen=True, slots=True)
class _Item:
    """One checked input and what calibration reads from it."""

    item: JudgeInput
    case_id: str
    claims: int
    shown_sha256: str
    answer_sha256: str
    group: tuple[str, str, bool]
    slices: frozenset[str]


def pick_items(
    items: Sequence[JudgeInput], *, count: int, seed: str
) -> tuple[JudgeInput, ...]:
    """Pick `count` items, taking turns over every language and answerability group.

    Within a group the order comes from the seed and the case ID, so the
    same seed always picks the same items, and nobody chooses them by hand.
    """
    if type(cast(object, count)) is not int or not MIN_ITEMS <= count <= MAX_ITEMS:
        raise CalibrationError(f"count must be from {MIN_ITEMS} to {MAX_ITEMS}")
    if type(cast(object, seed)) is not str or not _NAME.fullmatch(seed):
        raise CalibrationError("the seed must be lowercase words joined by hyphens")
    checked = _checked_inputs(items, at_least=count, at_most=None)
    groups: dict[tuple[str, str, bool], list[_Item]] = {}
    for item in checked:
        groups.setdefault(item.group, []).append(item)
    queues = [
        sorted(groups[group], key=lambda item: _sha256(f"{seed}\n{item.case_id}"))
        for group in sorted(groups)
    ]
    picked: list[JudgeInput] = []
    turn = 0
    while len(picked) < count:
        queue = queues[turn % len(queues)]
        if queue:
            picked.append(queue.pop(0).item)
        turn += 1
    return tuple(picked)


# 2. Sheet.


def write_sheet(
    folder: Path, rater: str, items: Sequence[JudgeInput], *, secret: bytes
) -> Path:
    """Write `<rater>.json` (every value `todo`) and `<rater>.md` into `folder`.

    Both files are readable by their owner only. When the ratings file
    exists, nothing is written, so a person's ratings cannot be wiped.
    """
    _check_secret(secret)
    _check_rater(rater)
    if not isinstance(cast(object, folder), Path):
        raise CalibrationError("folder must be a Path")
    checked = _checked_inputs(items, at_least=MIN_ITEMS, at_most=MAX_ITEMS)
    keyed = sorted(
        ((item_key(secret, rater, item.case_id), item) for item in checked),
        key=lambda pair: pair[0],
    )
    if len({key for key, _ in keyed}) != len(keyed):
        raise CalibrationError("two items share a key; pick other items")
    entries: list[dict[str, object]] = []
    for key, item in keyed:
        entries.append(
            {
                "item": key,
                "shown_sha256": item.shown_sha256,
                "claims": item.claims,
                "correctness": TODO if item.claims else None,
                "completeness": [TODO] * item.claims if item.claims else None,
                "faithfulness": TODO,
                "note": "",
            }
        )
    document = {
        "format": CALIBRATION_FORMAT,
        "rater": rater,
        "rubric_version": RUBRIC_VERSION,
        "rubric_sha256": RUBRIC_SHA256,
        "items": entries,
    }
    sheet = worksheet(rater, [(key, item.item) for key, item in keyed])
    ratings = folder / f"{rater}.json"
    failure = ""
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        failure = f"the folder cannot be made: {type(error).__name__}"
    if failure:
        raise CalibrationError(failure)
    _write_new_pair(
        ratings,
        json.dumps(document, indent=2, ensure_ascii=False) + "\n",
        folder / f"{rater}.md",
        sheet,
    )
    return ratings


def worksheet(rater: str, keyed: Sequence[tuple[str, JudgeInput]]) -> str:
    """The Markdown a rater reads: the rubric, then every item as the judge saw it."""
    lines = [
        f"# Calibration sheet: {rater}",
        "",
        f"Rate every item in `{rater}.json`: replace each `{TODO}` with a word"
        " from the rubric below. Rate only from what this sheet shows. Do not"
        " open the judge's results or another rater's file before you finish.",
        "",
        f"## Rubric ({RUBRIC_VERSION})",
        "",
    ]
    for dimension in DIMENSIONS:
        lines.append(f"**{dimension}**")
        lines.append("")
        for word, meaning in RUBRIC[dimension].items():
            lines.append(f"- `{word}`: {meaning}")
        lines.append("")
    lines.append(
        "Completeness takes one word per expected claim, in claim-number order."
        " An item with no expected claims answers a question the documents do"
        " not answer: rate its faithfulness only."
    )
    for key, item in keyed:
        lines += ["", f"## Item {key}", "", "### Question", ""]
        lines += _fenced(item.case.question)
        lines += ["", "### Answer", ""]
        lines += _fenced(item.answer)
        lines += ["", "### Expected claims", ""]
        if not item.case.claims:
            lines.append("None.")
        for number, claim in enumerate(item.case.claims):
            lines += [f"Claim {number}:", ""]
            lines += _fenced(claim.text)
            lines.append("")
        lines += ["", "### Evidence", ""]
        if not item.evidence:
            lines.append("None.")
        for number, text in enumerate(item.evidence):
            lines += [f"Evidence {number}:", ""]
            lines += _fenced(text)
            lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


# 3. Rate: the person edits the ratings file; this reads it back.

_Level = Literal["full", "partial", "none", "todo"]
_Coverage = Literal["covered", "not_covered", "todo"]


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _ItemFile(_File):
    item: str = Field(pattern=r"^[0-9a-f]{12}$")
    shown_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    claims: int = Field(ge=0, le=MAX_CLAIMS)
    correctness: _Level | None
    completeness: list[_Coverage] | None = Field(max_length=MAX_CLAIMS)
    faithfulness: _Level
    note: str = Field(max_length=MAX_NOTE_CHARACTERS)


class _RatingsFile(_File):
    format: Literal[1]
    rater: str = Field(max_length=64)
    rubric_version: str = Field(max_length=64)
    rubric_sha256: str = Field(max_length=64)
    items: list[_ItemFile] = Field(max_length=MAX_ITEMS)


_FIELDS = frozenset(_ItemFile.model_fields) | frozenset(_RatingsFile.model_fields)


def load_ratings(path: Path) -> Ratings:
    """Read one rater's file back, checking every value against the rubric's words."""
    if not isinstance(cast(object, path), Path):
        raise InvalidRatings("path must be a Path")
    raw = _read_bytes(path, MAX_RATINGS_FILE_BYTES)
    parsed = _parse(raw, path.name)
    _check_rater(parsed.rater)
    items: dict[str, RatedItem] = {}
    for entry in parsed.items:
        where = f"{path.name}: item {entry.item}"
        if entry.item in items:
            raise InvalidRatings(f"{where} appears twice")
        if entry.claims == 0:
            if entry.correctness is not None or entry.completeness is not None:
                raise InvalidRatings(
                    f"{where}: with no claims, only faithfulness is rated"
                )
            completeness = None
        else:
            if entry.correctness is None or entry.completeness is None:
                raise InvalidRatings(
                    f"{where}: correctness and completeness need a value"
                )
            if len(entry.completeness) != entry.claims:
                raise InvalidRatings(f"{where}: completeness needs one value per claim")
            completeness = tuple(_COVERED.get(word) for word in entry.completeness)
        items[entry.item] = RatedItem(
            shown_sha256=entry.shown_sha256,
            claims=entry.claims,
            correctness=_level(entry.correctness),
            completeness=completeness,
            faithfulness=_level(entry.faithfulness),
        )
    return Ratings(
        rater=parsed.rater,
        rubric_version=parsed.rubric_version,
        rubric_sha256=parsed.rubric_sha256,
        items=MappingProxyType(items),
    )


# 4. Calibrate.

_Unit = tuple[str, str, int | None]  # case ID, dimension, claim number


def calibrate(
    items: Sequence[JudgeInput],
    ratings: Sequence[Ratings],
    judge: JudgeRun,
    *,
    secret: bytes,
) -> Calibration:
    """Compare every rater with every other rater and with the judge."""
    _check_secret(secret)
    checked = _checked_inputs(items, at_least=MIN_ITEMS, at_most=MAX_ITEMS)
    raters = _checked_ratings(ratings)
    judgments, judged_answers = _judge_maps(judge)
    units: list[_Unit] = []
    values: dict[str, dict[_Unit, int | None]] = {name: {} for name in raters}
    values[JUDGE] = {}
    slices: dict[_Unit, frozenset[str]] = {}
    for name, given in raters.items():
        expected = {item_key(secret, name, item.case_id) for item in checked}
        if set(given) != expected:
            missing = len(expected - set(given))
            extra = len(set(given) - expected)
            raise CalibrationMismatch(
                f"rater {name}: {missing} items missing, {extra} not picked"
            )
    for item in checked:
        item_units = _units(item.case_id, item.claims)
        units += item_units
        for unit in item_units:
            slices[unit] = item.slices
        for name, given in raters.items():
            key = item_key(secret, name, item.case_id)
            rated = given[key]
            if rated.shown_sha256 != item.shown_sha256 or rated.claims != item.claims:
                raise StaleRating(f"rater {name}: item {key} was rated for other text")
            for unit, value in zip(item_units, _rated_values(rated), strict=True):
                values[name][unit] = value
        judged = _judged_values(item, judgments, judged_answers)
        for unit, value in zip(item_units, judged, strict=True):
            values[JUDGE][unit] = value
    names = list(raters)
    pairs = [
        (first, second)
        for index, first in enumerate(names)
        for second in names[index + 1 :]
    ] + [(name, JUDGE) for name in names]
    agreements = tuple(
        _agreement(first, second, dimension, name, units, values, slices)
        for first, second in pairs
        for dimension in DIMENSIONS
        for name in SLICES
    )
    progress = tuple(
        Progress(
            rater=name,
            rated=sum(value is not None for value in values[name].values()),
            unrated=sum(value is None for value in values[name].values()),
        )
        for name in [*names, JUDGE]
    )
    return Calibration(
        rubric_version=RUBRIC_VERSION,
        rubric_sha256=RUBRIC_SHA256,
        items=len(checked),
        raters=tuple(names),
        progress=progress,
        agreements=agreements,
        disagreements=_disagreements(units, [*names, JUDGE], values),
    )


def report(calibration: Calibration) -> str:
    """The calibration as Markdown tables: numbers, IDs, and names only."""
    if type(cast(object, calibration)) is not Calibration:
        raise CalibrationError("report needs a Calibration")
    lines = [
        "# Judge calibration",
        "",
        f"- Rubric: `{calibration.rubric_version}`"
        f" (`{calibration.rubric_sha256[:12]}`)",
        f"- Items: {calibration.items}",
        f"- Raters: {', '.join(calibration.raters)}",
        "",
        "## Progress",
        "",
        "| Rater | Rated units | Unrated units |",
        "|---|---:|---:|",
    ]
    lines += [f"| {p.rater} | {p.rated} | {p.unrated} |" for p in calibration.progress]
    lines += [
        "",
        "## Agreement",
        "",
        "Mean difference is the second rater minus the first, in levels:"
        " above 0 means the second is more lenient.",
        "",
        "| First | Second | Dimension | Slice | Compared | Skipped"
        " | Agreement | Kappa | Mean difference |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    lines += [
        f"| {a.first} | {a.second} | {a.dimension} | {a.slice} | {a.compared}"
        f" | {a.skipped} | {_number(a.agreement)} | {_number(a.kappa)}"
        f" | {_number(a.mean_difference)} |"
        for a in calibration.agreements
    ]
    lines += ["", "## Disagreements", ""]
    if not calibration.disagreements:
        lines.append("None.")
    else:
        names = [*calibration.raters, JUDGE]
        lines += [
            "| Case | Dimension | Claim | Spread | " + " | ".join(names) + " |",
            "|---|---|---:|---:|" + "---:|" * len(names),
        ]
        for d in calibration.disagreements:
            claim = "" if d.claim is None else str(d.claim)
            given = " | ".join(_value(d.values.get(name)) for name in names)
            lines.append(
                f"| {d.case_id} | {d.dimension} | {claim} | {d.spread} | {given} |"
            )
    return "\n".join(lines) + "\n"


# Checking what callers hand over.


def _checked_inputs(
    items: Sequence[JudgeInput], *, at_least: int, at_most: int | None
) -> tuple[_Item, ...]:
    if type(cast(object, items)) not in (list, tuple):
        raise CalibrationError("items must be a list or tuple of JudgeInput")
    given = tuple(items)
    if len(given) < at_least or (at_most is not None and len(given) > at_most):
        upper = "" if at_most is None else f" and at most {at_most}"
        raise CalibrationError(f"calibration needs at least {at_least}{upper} items")
    checked: list[_Item] = []
    seen: set[str] = set()
    for item in given:
        failure = ""
        one: _Item | None = None
        try:
            one = _checked_input(item)
        except JudgeRefused as error:
            failure = str(error)
        except AttributeError:
            # object.__delattr__ can empty a field of a slotted dataclass.
            failure = "a field of an input or its case is gone"
        if one is None:
            raise CalibrationError(failure)
        if one.case_id in seen:
            raise CalibrationError(f"case {one.case_id} appears twice")
        seen.add(one.case_id)
        checked.append(one)
    return tuple(checked)


def _checked_input(item: JudgeInput) -> _Item:
    # The judge's own checks: the same blinded text, the same limits.
    request = build_request(item)
    case = item.case
    # Case IDs reach errors and the report, and labels pick groups: both
    # are checked again, since a field can be swapped after loading.
    case_id = cast(object, case.case_id)
    if type(case_id) is not str or not _NAME.fullmatch(case_id):
        raise CalibrationError("a case ID must be lowercase words joined by hyphens")
    if (
        type(cast(object, case.question_language)) is not Language
        or type(cast(object, case.evidence_language)) not in (Language, type(None))
        or type(cast(object, case.answerability)) is not Answerability
    ):
        raise CalibrationError(f"case {case_id}: a label was changed after loading")
    question = case.question_language.value
    evidence = case.evidence_language
    names = {"all", f"question-{question}"}
    if evidence is not None and evidence is not case.question_language:
        names.add("cross-language")
    return _Item(
        item=item,
        case_id=request.case_id,
        claims=request.claims,
        shown_sha256=_sha256(request.payload()),
        answer_sha256=request.answer_sha256,
        group=(
            question,
            evidence.value if evidence is not None else "none",
            case.answerability is Answerability.ANSWERABLE,
        ),
        slices=frozenset(names) & frozenset(SLICES),
    )


def _checked_ratings(ratings: Sequence[Ratings]) -> dict[str, dict[str, RatedItem]]:
    """Copy every rater's items into plain dicts, checking each value's type."""
    if type(cast(object, ratings)) not in (list, tuple):
        raise InvalidRatings("ratings must be a list or tuple of Ratings")
    given = tuple(ratings)
    if not 1 <= len(given) <= MAX_RATERS:
        raise InvalidRatings(f"calibration needs 1 to {MAX_RATERS} raters")
    checked: dict[str, dict[str, RatedItem]] = {}
    for rating in given:
        if type(cast(object, rating)) is not Ratings:
            raise InvalidRatings("each rating must be a Ratings")
        try:
            rater = cast(object, rating.rater)
            version = cast(object, rating.rubric_version)
            fingerprint = cast(object, rating.rubric_sha256)
            items = cast(object, rating.items)
        except AttributeError:
            raise InvalidRatings("a field of a Ratings is gone") from None
        _check_rater(rater)
        name = cast(str, rater)
        if name in checked:
            raise InvalidRatings(f"rater {name} appears twice")
        if (
            type(version) is not str
            or version != RUBRIC_VERSION
            or type(fingerprint) is not str
            or fingerprint != RUBRIC_SHA256
        ):
            raise StaleRating(f"rater {name} rated under another rubric")
        checked[name] = _copied_items(name, items)
    return checked


def _copied_items(name: str, items: object) -> dict[str, RatedItem]:
    if type(items) not in (dict, MappingProxyType):
        raise InvalidRatings(f"rater {name}: items must be a dict")
    failure = ""
    copied: dict[str, RatedItem] = {}
    pairs: list[tuple[object, object]] = []
    try:
        # Unpacked here too: a proxy can wrap any mapping, whose methods
        # and pairs may be anything.
        pairs = [
            (key, rated) for key, rated in cast(Mapping[object, object], items).items()
        ]
    except Exception:
        failure = f"rater {name}: items cannot be read"
    if failure:
        raise InvalidRatings(failure)
    for key, rated in pairs:
        if type(key) is not str:
            raise InvalidRatings(f"rater {name}: item keys must be text")
        copied[key] = _checked_rated(f"rater {name}: item {key}", rated)
    return copied


def _checked_rated(where: str, rated: object) -> RatedItem:
    if type(rated) is not RatedItem:
        raise InvalidRatings(f"{where} must be a RatedItem")
    try:
        shown = cast(object, rated.shown_sha256)
        claims = cast(object, rated.claims)
        levels = (cast(object, rated.correctness), cast(object, rated.faithfulness))
        coverage = cast(object, rated.completeness)
    except AttributeError:
        raise InvalidRatings(f"{where}: a field is gone") from None
    if type(shown) is not str or not _SHA256.fullmatch(shown):
        raise InvalidRatings(f"{where}: shown_sha256 must be a SHA-256")
    if type(claims) is not int or not 0 <= claims <= MAX_CLAIMS:
        raise InvalidRatings(f"{where}: claims must be from 0 to {MAX_CLAIMS}")
    if any(value is not None and type(value) is not Level for value in levels):
        raise InvalidRatings(f"{where}: a level must be a Level or None")
    if claims == 0:
        if levels[0] is not None or coverage is not None:
            raise InvalidRatings(f"{where}: with no claims, only faithfulness is rated")
    elif (
        type(coverage) is not tuple
        or len(cast(tuple[object, ...], coverage)) != claims
        or not all(
            value is None or type(value) is bool
            for value in cast(tuple[object, ...], coverage)
        )
    ):
        raise InvalidRatings(f"{where}: completeness needs one value per claim")
    return rated


def _judge_maps(judge: JudgeRun) -> tuple[dict[str, object], dict[str, object]]:
    """Copy the judge's two maps into plain dicts with text keys."""
    if type(cast(object, judge)) is not JudgeRun:
        raise CalibrationMismatch("judge must be a JudgeRun")
    try:
        judgments = cast(object, judge.judgments)
        answers = cast(object, judge.answer_sha256)
    except AttributeError:
        raise CalibrationMismatch("a field of the judge run is gone") from None
    if type(judgments) is not dict or type(answers) is not dict:
        raise CalibrationMismatch("the judge run must map case IDs in dicts")
    copied: list[dict[str, object]] = []
    for mapping in (
        cast(dict[object, object], judgments),
        cast(dict[object, object], answers),
    ):
        pairs = mapping.items()
        # Only text keys are kept, so a lookup never compares a hostile key.
        copied.append({key: value for key, value in pairs if type(key) is str})
    return copied[0], copied[1]


def _units(case_id: str, claims: int) -> list[_Unit]:
    if not claims:
        return [(case_id, "faithfulness", None)]
    return [
        (case_id, "correctness", None),
        *((case_id, "completeness", number) for number in range(claims)),
        (case_id, "faithfulness", None),
    ]


def _rated_values(rated: RatedItem) -> list[int | None]:
    if rated.claims == 0:
        return [_int(rated.faithfulness)]
    return [
        _int(rated.correctness),
        *(_int(value) for value in rated.completeness or ()),
        _int(rated.faithfulness),
    ]


def _judged_values(
    item: _Item, judgments: dict[str, object], answers: dict[str, object]
) -> list[int | None]:
    where = f"case {item.case_id}"
    judgment = judgments.get(item.case_id)
    if judgment is None:
        raise CalibrationMismatch(f"{where} has no judge judgment")
    judged_answer = answers.get(item.case_id)
    if type(judged_answer) is not str or judged_answer != item.answer_sha256:
        raise StaleRating(f"{where}: the judge judged another Answer")
    if type(judgment) is not AnswerJudgment:
        raise CalibrationMismatch(f"{where}: the judgment must be an AnswerJudgment")
    try:
        # The scorer's own checks: types, rubric version, what applies.
        score_answer(item.item.case, judgment)
    except AnswerScoringError:
        raise CalibrationMismatch(
            f"{where}: the judge's judgment does not fit its case"
        ) from None
    if judgment.decision is not Decision.ANSWER:
        raise CalibrationMismatch(f"{where}: the judge's judgment is an abstention")
    if not item.claims:
        return [_int(judgment.faithfulness)]
    coverage = judgment.completeness
    covered = (
        [None] * item.claims
        if isinstance(coverage, Missing) or coverage is None
        else [_int(value) for value in coverage]
    )
    return [_int(judgment.correctness), *covered, _int(judgment.faithfulness)]


def _int(value: Level | Missing | bool | None) -> int | None:
    if value is None or isinstance(value, Missing):
        return None
    return int(value)


# Numbers.


def _agreement(
    first: str,
    second: str,
    dimension: str,
    slice_name: str,
    units: list[_Unit],
    values: dict[str, dict[_Unit, int | None]],
    slices: dict[_Unit, frozenset[str]],
) -> Agreement:
    pairs: list[tuple[int, int]] = []
    skipped = 0
    for unit in units:
        if unit[1] != dimension or slice_name not in slices[unit]:
            continue
        a = values[first][unit]
        b = values[second][unit]
        if a is None or b is None:
            skipped += 1
        else:
            pairs.append((a, b))
    compared = len(pairs)
    if not compared:
        return Agreement(
            first, second, dimension, slice_name, 0, skipped, None, None, None
        )
    observed = Fraction(sum(a == b for a, b in pairs), compared)
    firsts = Counter(a for a, _ in pairs)
    seconds = Counter(b for _, b in pairs)
    # Chance agreement: how often two raters who kept their own mix of
    # values, but gave them at random, would still agree.
    chance = sum(
        (
            Fraction(firsts[value], compared) * Fraction(seconds[value], compared)
            for value in firsts.keys() | seconds.keys()
        ),
        Fraction(0),
    )
    kappa = None if chance == 1 else (observed - chance) / (1 - chance)
    difference = Fraction(sum(b - a for a, b in pairs), compared)
    return Agreement(
        first,
        second,
        dimension,
        slice_name,
        compared,
        skipped,
        observed,
        kappa,
        difference,
    )


def _disagreements(
    units: list[_Unit], names: list[str], values: dict[str, dict[_Unit, int | None]]
) -> tuple[Disagreement, ...]:
    found: list[Disagreement] = []
    for unit in units:
        given = {name: values[name][unit] for name in names}
        present = [value for value in given.values() if value is not None]
        if len(set(present)) > 1:
            found.append(
                Disagreement(
                    case_id=unit[0],
                    dimension=unit[1],
                    claim=unit[2],
                    values=MappingProxyType(given),
                    spread=max(present) - min(present),
                )
            )
    order = {name: index for index, name in enumerate(DIMENSIONS)}
    found.sort(key=lambda d: (-d.spread, d.case_id, order[d.dimension], d.claim or 0))
    return tuple(found)


# Small helpers.


def _level(word: str | None) -> Level | None:
    return None if word is None else _LEVELS.get(word)


def _check_rater(rater: object) -> None:
    if (
        type(rater) is not str
        or len(rater) > 64
        or not _NAME.fullmatch(rater)
        or rater == JUDGE
    ):
        raise InvalidRatings(
            "a rater must be lowercase words joined by hyphens, not 'judge'"
        )


def _check_secret(secret: object) -> None:
    if (
        type(secret) is not bytes
        or not MIN_SECRET_BYTES <= len(secret) <= MAX_SECRET_BYTES
    ):
        raise CalibrationError(
            f"the secret must be {MIN_SECRET_BYTES} to {MAX_SECRET_BYTES} bytes"
        )


def _number(value: Fraction | None) -> str:
    return "n/a" if value is None else f"{float(value):.3f}"


def _value(value: int | None) -> str:
    return "-" if value is None else str(value)


def _fenced(text: str) -> list[str]:
    # A fence longer than any backtick run inside, so the text cannot close
    # it. The judge's checks allow only "\n" and "\t" as control characters,
    # so splitting on "\n" keeps every line, blank ones too, as the judge read it.
    longest = run = 0
    for char in text:
        run = run + 1 if char == "`" else 0
        longest = max(longest, run)
    fence = "`" * max(3, longest + 1)
    return [fence + "text", *text.split("\n"), fence]


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Files.


def _read_bytes(path: Path, limit: int) -> bytes:
    # A pipe would block the read; the open file must be a regular one.
    failure = ""
    raw = b""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                failure = f"{path.name} is not a regular file"
            else:
                raw = file.read(limit + 1)
    except OSError as error:
        failure = f"{path.name} cannot be read: {type(error).__name__}"
    if not failure and len(raw) > limit:
        failure = f"{path.name} is larger than {limit} bytes"
    if failure:
        raise InvalidRatings(failure)
    return raw


def _parse(raw: bytes, what: str) -> _RatingsFile:
    # Every error is raised outside its `except`, so no parser error, which
    # holds the file's text, travels with it.
    failure = f"{what}: the file is not valid UTF-8 JSON with unique keys"
    try:
        # "utf-8-sig" also accepts the byte-order mark some editors add.
        document = json.loads(
            raw.decode("utf-8-sig"),
            parse_constant=_no_constant,
            object_pairs_hook=_unique_keys,
        )
    except ValueError, RecursionError:
        pass
    else:
        try:
            return _RatingsFile.model_validate(document)
        except ValidationError as error:
            first = error.errors(include_input=False, include_url=False)[0]
            # An unknown key is file content too, so only field names show.
            place = ".".join(
                str(part) if isinstance(part, int) or part in _FIELDS else "<unknown>"
                for part in first["loc"]
            )
            failure = f"{what}: {place or 'file'}: {first['msg']}"
        except RecursionError:
            failure = f"{what}: the file is nested too deeply"
    raise InvalidRatings(failure)


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    # With a repeated key, json keeps the last value; a person may have
    # edited the first one. Refuse instead of guessing.
    document = dict(pairs)
    if len(document) != len(pairs):
        raise ValueError("a key appears twice")
    return document


def _no_constant(name: str) -> None:
    raise ValueError("NaN and Infinity are not JSON")


def _write_new_pair(ratings: Path, ratings_text: str, sheet: Path, text: str) -> None:
    """Create `ratings` only if it does not exist, then replace `sheet`.

    Each file is first written whole to a fresh temporary file: a unique
    name, created exclusively, mode 0600. No fixed name means a planted or
    leftover file, or a link, can never be written through.
    """
    partials: list[Path] = []
    failure = ""
    exists = False
    try:
        for content in (ratings_text, text):
            descriptor, name = tempfile.mkstemp(
                dir=ratings.parent, prefix=".calibration-", suffix=".partial"
            )
            partials.append(Path(name))
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
        # A link fails when the name exists, even as a dangling link, so
        # ratings made meanwhile by another run are never overwritten.
        os.link(partials[0], ratings, follow_symlinks=False)
        linked = partials[0].stat().st_ino
        try:
            # A rename replaces the sheet's name whole, never a file it links to.
            partials[1].replace(sheet)
        except OSError:
            # No sheet, so no ratings file either: a rerun can write both.
            if ratings.lstat().st_ino == linked:
                ratings.unlink()
            raise
    except FileExistsError:
        exists = True
    except (OSError, UnicodeEncodeError) as error:
        failure = f"the sheet cannot be written: {type(error).__name__}"
    finally:
        for partial in partials:
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
    if exists:
        raise SheetExists(f"{ratings.name} exists; rate in it or move it away")
    if failure:
        raise CalibrationError(failure)
