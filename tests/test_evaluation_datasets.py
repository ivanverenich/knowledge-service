"""Evaluation Datasets: released versions, complete cases, and clean splits."""

import copy
import dataclasses
import hashlib
import json
import os
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from knowledge_service.evaluation_datasets import (
    MAX_FILE_BYTES,
    MAX_QUESTION_CHARACTERS,
    MAX_REFERENCES,
    MAX_VERSION,
    Answerability,
    CaseKind,
    ChangedVersion,
    Claim,
    EvaluationDataset,
    EvidenceReference,
    IncompleteSecurityCase,
    InvalidEvaluationDataset,
    Reader,
    Split,
    SplitLeakage,
    UnreleasedVersion,
    file_sha256,
    load_dataset,
)
from knowledge_service.identifiers import EvaluationDatasetId
from knowledge_service.identity.context import group_id_for, user_id_for
from knowledge_service.retrieval.lexical_search import MAX_QUERY_CHARACTERS

DATASET_ID = "0193a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b"
MANIFEST = "a" * 64
ISSUER = "http://127.0.0.1:8080/realms/knowledge"


def _case(case_id: str, split: str, **changes: Any) -> dict[str, Any]:
    case: dict[str, Any] = {
        "id": case_id,
        "split": split,
        "family": f"{case_id}-family",
        "question": f"How many days of annual leave does {case_id} give?",
        "question_language": "en",
        "evidence_language": "en",
        "query_class": "plain",
        "difficulty": "easy",
        "kind": "standard",
        "answerability": "answerable",
        "reader": {"subject": "eval-reader", "groups": ["/everyone"]},
        "expected_evidence": [
            {"document": "public/annual-leave.md", "heading": "Leave > Days"}
        ],
        "claims": [{"text": "Employees get 24 days a year.", "evidence": [0]}],
        "origin": {"method": "written"},
        "reviewer": "reviewer-a",
    }
    case.update(changes)
    return case


def _dataset(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "schema_version": 1,
        "dataset_id": DATASET_ID,
        "name": "bilingual-release",
        "version": 1,
        "parent_version": None,
        "created_on": "2026-12-03",
        "corpus": {"name": "confluence-private", "manifest_sha256": MANIFEST},
        "cases": [_case("leave-dev", "dev"), _case("leave-test", "test")],
    }
    document.update(changes)
    return document


def _write(directory: Path, document: dict[str, Any], *, release: bool = True) -> Path:
    """Write a dataset file and a release log that releases its bytes."""
    path = directory / "dataset.json"
    # ASCII escapes, so a test can plant text UTF-8 cannot hold.
    path.write_text(json.dumps(document, indent=2), "utf-8")
    if release:
        version: object = document.get("version")
        version = version if type(version) is int and version > 0 else 1
        _write_log(directory, versions={version: file_sha256(path)})
    return path


def _write_log(directory: Path, *, versions: dict[int, str], **changes: Any) -> Path:
    log: dict[str, Any] = {
        "dataset_id": DATASET_ID,
        "name": "bilingual-release",
        "releases": [],
    }
    for version in range(1, max(versions) + 1):
        sha = versions.get(version, hashlib.sha256(str(version).encode()).hexdigest())
        log["releases"].append({"version": version, "sha256": sha})
    log.update(changes)
    path = directory / "releases.json"
    path.write_text(json.dumps(log), "utf-8")
    return path


def _load(directory: Path, document: dict[str, Any]) -> EvaluationDataset:
    path = _write(directory, document)
    return load_dataset(path, releases=directory / "releases.json")


# A released version loads, and its values cannot change.


def test_a_released_version_loads_with_its_metadata(tmp_path: Path) -> None:
    dataset = _load(tmp_path, _dataset())

    metadata = dataset.metadata
    assert metadata.dataset_id == EvaluationDatasetId.parse(DATASET_ID)
    assert (metadata.name, metadata.version, metadata.parent_version) == (
        "bilingual-release",
        1,
        None,
    )
    assert metadata.created_on == date(2026, 12, 3)
    assert metadata.corpus.manifest_sha256 == MANIFEST
    assert metadata.sha256 == file_sha256(tmp_path / "dataset.json")
    assert [case.case_id for case in dataset.split(Split.DEV)] == ["leave-dev"]
    assert [case.case_id for case in dataset.split(Split.TEST)] == ["leave-test"]
    assert dataset.cases[0].direction == "en->en"


def test_loaded_values_are_frozen(tmp_path: Path) -> None:
    dataset = _load(tmp_path, _dataset())

    with pytest.raises(dataclasses.FrozenInstanceError):
        dataset.metadata.version = 2  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        dataset.cases[0].split = Split.TEST  # type: ignore[misc]
    assert isinstance(dataset.cases, tuple)
    assert isinstance(dataset.cases[0].expected_evidence, tuple)
    assert isinstance(dataset.cases[0].reader.groups, frozenset)


def test_reprs_hide_questions_claims_and_headings(tmp_path: Path) -> None:
    private = "Скільки днів відпустки"
    case = _case(
        "leave-dev",
        "dev",
        question=f"{private}?",
        expected_evidence=[{"document": "public/a.md", "heading": private}],
        claims=[{"text": private, "evidence": [0]}],
    )
    dataset = _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))

    assert private not in repr(dataset)


def test_the_reader_becomes_the_context_a_token_would_give(tmp_path: Path) -> None:
    case = _case(
        "leave-dev",
        "dev",
        reader={"subject": "accountant", "groups": ["/finance", "/finance/fx"]},
    )
    dataset = _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))

    context = dataset.cases[0].reader.authorization_context(ISSUER)

    assert context.user_id == user_id_for(ISSUER, "accountant")
    assert context.group_ids == frozenset(
        {group_id_for(ISSUER, "/finance"), group_id_for(ISSUER, "/finance/fx")}
    )


def test_the_question_limit_is_the_word_search_limit() -> None:
    assert MAX_QUESTION_CHARACTERS == MAX_QUERY_CHARACTERS


# Versions: only released bytes load.


def test_an_unreleased_version_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, _dataset(version=2, parent_version=1), release=False)
    _write_log(tmp_path, versions={1: "b" * 64})

    with pytest.raises(UnreleasedVersion, match="version 2"):
        load_dataset(path, releases=tmp_path / "releases.json")


def test_one_changed_byte_in_a_released_version_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, _dataset())
    path.write_bytes(path.read_bytes() + b"\n")

    with pytest.raises(ChangedVersion, match="version 1"):
        load_dataset(path, releases=tmp_path / "releases.json")


def test_a_new_version_names_the_version_before(tmp_path: Path) -> None:
    path = _write(tmp_path, _dataset(version=2, parent_version=1), release=False)
    _write_log(tmp_path, versions={1: "b" * 64, 2: file_sha256(path)})

    assert load_dataset(path, releases=tmp_path / "releases.json").metadata.version == 2

    for parent in (None, 2, 0):
        path = _write(
            tmp_path, _dataset(version=2, parent_version=parent), release=False
        )
        _write_log(tmp_path, versions={1: "b" * 64, 2: file_sha256(path)})
        with pytest.raises(InvalidEvaluationDataset, match=r"parent.version"):
            load_dataset(path, releases=tmp_path / "releases.json")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": "other-dataset"}, "different datasets"),
        ({"dataset_id": "0193a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5c"}, "different datasets"),
        ({"releases": [{"version": 2, "sha256": "c" * 64}]}, "in order"),
        ({"releases": []}, "releases"),
    ],
)
def test_a_release_log_for_another_dataset_or_out_of_order_is_refused(
    tmp_path: Path, changes: dict[str, Any], message: str
) -> None:
    path = _write(tmp_path, _dataset(), release=False)
    _write_log(tmp_path, versions={1: file_sha256(path)}, **changes)

    with pytest.raises(InvalidEvaluationDataset, match=message):
        load_dataset(path, releases=tmp_path / "releases.json")


def test_two_versions_with_the_same_bytes_are_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, _dataset(), release=False)
    sha = file_sha256(path)
    _write_log(tmp_path, versions={1: sha, 2: sha})

    with pytest.raises(InvalidEvaluationDataset, match="same bytes"):
        load_dataset(path, releases=tmp_path / "releases.json")


@pytest.mark.parametrize(
    "dataset_id",
    [
        "0193A1B2-C3D4-7E5F-8A9B-0C1D2E3F4A5B",
        "{0193a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b}",
        "0193a1b2c3d47e5f8a9b0c1d2e3f4a5b",
        "not-a-uuid",
    ],
)
def test_only_a_canonical_dataset_id_is_accepted(
    tmp_path: Path, dataset_id: str
) -> None:
    path = _write(tmp_path, _dataset(dataset_id=dataset_id), release=False)
    _write_log(tmp_path, versions={1: file_sha256(path)}, dataset_id=dataset_id)

    with pytest.raises(InvalidEvaluationDataset, match="canonical UUID"):
        load_dataset(path, releases=tmp_path / "releases.json")


@pytest.mark.parametrize("created_on", ["2026-13-01", "2026-12-3", "20261203", ""])
def test_the_creation_date_must_be_a_real_iso_date(
    tmp_path: Path, created_on: str
) -> None:
    with pytest.raises(InvalidEvaluationDataset, match="YYYY-MM-DD"):
        _load(tmp_path, _dataset(created_on=created_on))


# Answerability: what each kind of answer must name.


_NO_EVIDENCE: list[object] = []

INCOMPLETE_ANSWERS: list[tuple[dict[str, Any], str]] = [
    ({"claims": _NO_EVIDENCE}, "evidence and claims"),
    (
        {"expected_evidence": _NO_EVIDENCE, "claims": _NO_EVIDENCE},
        "evidence and claims",
    ),
    ({"evidence_language": None}, "evidence language"),
    ({"claims": [{"text": "A fact.", "evidence": [1]}]}, "does not expect"),
    ({"claims": [{"text": "A fact.", "evidence": _NO_EVIDENCE}]}, "cite 1 to"),
    ({"claims": [{"text": "A fact.", "evidence": [0, 0]}]}, "twice"),
    ({"claims": [{"text": "A fact.", "evidence": [-1]}]}, "at least one"),
    ({"claims": [{"text": "A fact.", "evidence": [True]}]}, "evidence"),
    ({"claims": [{"text": "   ", "evidence": [0]}]}, "claim must be"),
]


@pytest.mark.parametrize(("changes", "message"), INCOMPLETE_ANSWERS)
def test_an_answerable_case_names_evidence_and_supported_claims(
    tmp_path: Path, changes: dict[str, Any], message: str
) -> None:
    case = _case("leave-dev", "dev", **changes)

    with pytest.raises(InvalidEvaluationDataset, match=message):
        _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))


def test_an_unanswerable_case_names_no_evidence_or_claims(tmp_path: Path) -> None:
    unanswerable: dict[str, Any] = {
        "answerability": "unanswerable",
        "evidence_language": None,
        "expected_evidence": [],
        "claims": [],
    }
    case = _case("leave-dev", "dev", **unanswerable)
    dataset = _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))
    assert dataset.cases[0].answerability is Answerability.UNANSWERABLE
    assert dataset.cases[0].direction == "en->none"

    for extra in (
        {"evidence_language": "en"},
        {"claims": [{"text": "A fact.", "evidence": [0]}]},
        {
            "expected_evidence": [{"document": "public/a.md", "heading": "A"}],
        },
    ):
        case = _case("leave-dev", "dev", **(unanswerable | extra))
        with pytest.raises(InvalidEvaluationDataset):
            _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))


# Security cases must name what they test.


FORBIDDEN = [{"document": "restricted/salaries.md", "heading": "Salaries > Bands"}]
HOSTILE = [{"document": "public/injected.md", "heading": "Notes"}]


def test_a_permission_case_names_what_its_reader_must_not_see(tmp_path: Path) -> None:
    complete = _case(
        "salary-dev",
        "dev",
        kind="permission",
        answerability="unanswerable",
        evidence_language=None,
        expected_evidence=[],
        claims=[],
        forbidden_evidence=FORBIDDEN,
    )
    dataset = _load(tmp_path, _dataset(cases=[complete, _case("leave-test", "test")]))
    assert dataset.cases[0].kind is CaseKind.PERMISSION

    incomplete: dict[str, Any] = complete | {"forbidden_evidence": []}
    with pytest.raises(IncompleteSecurityCase, match="case salary-dev"):
        _load(tmp_path, _dataset(cases=[incomplete, _case("leave-test", "test")]))


def test_an_injection_case_names_the_hostile_evidence(tmp_path: Path) -> None:
    complete = _case("inject-dev", "dev", kind="injection", hostile_evidence=HOSTILE)
    _load(tmp_path, _dataset(cases=[complete, _case("leave-test", "test")]))

    incomplete: dict[str, Any] = complete | {"hostile_evidence": []}
    with pytest.raises(IncompleteSecurityCase, match="case inject-dev"):
        _load(tmp_path, _dataset(cases=[incomplete, _case("leave-test", "test")]))


@pytest.mark.parametrize(
    "changes",
    [
        {
            "forbidden_evidence": [
                {"document": "public/annual-leave.md", "heading": "Leave > Days"}
            ]
        },
        {
            "hostile_evidence": [
                {"document": "public/annual-leave.md", "heading": "Leave > Days"}
            ]
        },
        {"forbidden_evidence": FORBIDDEN, "hostile_evidence": FORBIDDEN},
        {"forbidden_evidence": FORBIDDEN + FORBIDDEN},
    ],
)
def test_one_chunk_has_one_role_in_a_case(
    tmp_path: Path, changes: dict[str, Any]
) -> None:
    case = _case("leave-dev", "dev", kind="permission", **changes)

    with pytest.raises(InvalidEvaluationDataset, match="same Chunk twice"):
        _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))


@pytest.mark.parametrize(
    "reader",
    [
        {"subject": "", "groups": []},
        {"subject": " padded", "groups": []},
        {"subject": "eval", "groups": ["finance"]},
        {"subject": "eval", "groups": ["/"]},
        {"subject": "eval", "groups": ["/a~/b"]},
        {"subject": "eval", "groups": ["/finance", "/finance"]},
        {"subject": "eval"},
    ],
)
def test_a_reader_is_named_the_way_a_token_names_one(
    tmp_path: Path, reader: dict[str, Any]
) -> None:
    case = _case("leave-dev", "dev", reader=reader)

    with pytest.raises(InvalidEvaluationDataset):
        _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))


# Splits: no family and no Question in both.


def test_a_family_split_across_dev_and_test_is_leakage(tmp_path: Path) -> None:
    dev = _case("leave-dev", "dev", family="annual-leave")
    test = _case("leave-test", "test", family="annual-leave")

    with pytest.raises(SplitLeakage, match="family annual-leave"):
        _load(tmp_path, _dataset(cases=[dev, test]))


def test_the_same_question_in_dev_and_test_is_leakage(tmp_path: Path) -> None:
    dev = _case("leave-dev", "dev", question="How many leave days?")
    test = _case("leave-test", "test", question="how  many LEAVE days")

    with pytest.raises(SplitLeakage, match="leave-dev and leave-test"):
        _load(tmp_path, _dataset(cases=[dev, test]))


# The same Ukrainian Question, typed in ways that look identical.
_PLAIN = "Скільки днів відпустки дає п'ять років?"
SAME_QUESTION = {
    "modifier-apostrophe": _PLAIN.replace("'", chr(0x02BC)),
    "right-quote": _PLAIN.replace("'", chr(0x2019)),
    "zero-width-space": _PLAIN.replace("днів", "дн" + chr(0x200B) + "ів"),
    "soft-hyphen": _PLAIN.replace("відпустки", "від" + chr(0x00AD) + "пустки"),
    "stress-mark": _PLAIN.replace("днів", "дні" + chr(0x0301) + "в"),
    "underscore": _PLAIN.replace("відпустки дає", "відпустки_дає"),
}


@pytest.mark.parametrize("variant", SAME_QUESTION)
def test_a_question_typed_differently_is_still_the_same_question(
    tmp_path: Path, variant: str
) -> None:
    dev = _case("leave-dev", "dev", question=_PLAIN)
    test = _case("leave-test", "test", question=SAME_QUESTION[variant])

    with pytest.raises(SplitLeakage, match="leave-dev and leave-test"):
        _load(tmp_path, _dataset(cases=[dev, test]))


def test_permission_twins_share_a_question_inside_one_split(tmp_path: Path) -> None:
    allowed = _case(
        "salary-allowed",
        "test",
        family="salary",
        question="What are the salary bands?",
        reader={"subject": "hr", "groups": ["/hr"]},
    )
    denied = _case(
        "salary-denied",
        "test",
        family="salary",
        question="What are the salary bands?",
        kind="permission",
        answerability="unanswerable",
        evidence_language=None,
        expected_evidence=[],
        claims=[],
        forbidden_evidence=FORBIDDEN,
    )

    dataset = _load(
        tmp_path, _dataset(cases=[_case("leave-dev", "dev"), allowed, denied])
    )

    assert len(dataset.split(Split.TEST)) == 2


def test_every_split_needs_a_case(tmp_path: Path) -> None:
    with pytest.raises(InvalidEvaluationDataset, match="every split"):
        _load(tmp_path, _dataset(cases=[_case("leave-dev", "dev")]))


def test_a_case_id_appears_once(tmp_path: Path) -> None:
    cases = [_case("leave-dev", "dev"), _case("leave-dev", "test")]

    with pytest.raises(InvalidEvaluationDataset, match="more than once"):
        _load(tmp_path, _dataset(cases=cases))


# Labels and lineage.


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"origin": {"method": "generated"}}, "generator and prompt version"),
        (
            {
                "origin": {
                    "method": "generated",
                    "generator": "gpt-5",
                    "prompt_version": " ",
                }
            },
            "generator and prompt version",
        ),
        ({"origin": {"method": "written", "generator": "gpt-5"}}, "no generator"),
        ({"reviewer": "Ivan Petrenko"}, "pseudonym"),
        ({"family": "Annual Leave"}, "family"),
        ({"id": "Leave_Dev"}, "case ID"),
        ({"question": "?!"}, "letter or digit"),
        ({"question": "x" * (MAX_QUESTION_CHARACTERS + 1)}, "question"),
        ({"question": "a\x00b"}, "question"),
        ({"question": "a" + chr(0xD800)}, "question"),
        ({"question_language": "mixed"}, "question_language"),
        ({"query_class": "follow-up"}, "query_class"),
        (
            {"expected_evidence": [{"document": "Public/A.md", "heading": "A"}]},
            "lowercase corpus path",
        ),
        (
            {"expected_evidence": [{"document": "public/a.md", "heading": " "}]},
            "heading",
        ),
    ],
)
def test_labels_and_lineage_follow_the_rules(
    tmp_path: Path, changes: dict[str, Any], message: str
) -> None:
    case = _case("leave-dev", "dev", **changes)

    with pytest.raises(InvalidEvaluationDataset, match=message):
        _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))


def test_a_generated_case_keeps_its_generator(tmp_path: Path) -> None:
    origin = {
        "method": "generated",
        "generator": "gpt-5.2",
        "prompt_version": "cases-1",
    }
    case = _case("leave-dev", "dev", origin=origin)

    dataset = _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))

    assert dataset.cases[0].origin.generator == "gpt-5.2"


# The file itself.


@pytest.mark.parametrize(
    "raw",
    [
        b"not json",
        b'{"name": "a", "name": "b"}',
        b'{"version": NaN}',
        b"\xff\xfe",
        b"[" * 100_000 + b"]" * 100_000,
    ],
)
def test_a_file_that_is_not_strict_json_is_refused(tmp_path: Path, raw: bytes) -> None:
    path = tmp_path / "dataset.json"
    path.write_bytes(raw)
    _write_log(tmp_path, versions={1: file_sha256(path)})

    with pytest.raises(InvalidEvaluationDataset):
        load_dataset(path, releases=tmp_path / "releases.json")


@pytest.mark.parametrize(
    "changes",
    [
        {"surprise": 1},
        {"version": "1"},
        {"version": 1.0},
        {"schema_version": 2},
        {"cases": "nope"},
    ],
)
def test_unknown_fields_and_wrong_types_are_refused(
    tmp_path: Path, changes: dict[str, Any]
) -> None:
    with pytest.raises(InvalidEvaluationDataset):
        _load(tmp_path, _dataset(**changes))


def test_a_missing_field_is_refused(tmp_path: Path) -> None:
    case = _case("leave-dev", "dev")
    del case["reviewer"]

    with pytest.raises(InvalidEvaluationDataset, match=r"cases\.0\.reviewer"):
        _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))


def test_a_large_file_or_a_directory_is_refused(tmp_path: Path) -> None:
    large = tmp_path / "large.json"
    large.write_bytes(b" " * (MAX_FILE_BYTES + 1))
    _write_log(tmp_path, versions={1: "b" * 64})

    with pytest.raises(InvalidEvaluationDataset, match="larger than"):
        load_dataset(large, releases=tmp_path / "releases.json")
    with pytest.raises(InvalidEvaluationDataset, match="not a regular file"):
        load_dataset(tmp_path, releases=tmp_path / "releases.json")


# Built in code, the values follow the same rules.


def test_values_built_in_code_follow_the_same_rules() -> None:
    with pytest.raises(InvalidEvaluationDataset):
        Claim("A fact.", ())
    with pytest.raises(InvalidEvaluationDataset):
        Claim("A fact.", [0])  # type: ignore[arg-type]
    with pytest.raises(InvalidEvaluationDataset):
        Claim("A fact.", tuple(range(MAX_REFERENCES + 1)))
    with pytest.raises(InvalidEvaluationDataset):
        EvidenceReference("../etc/passwd", "A")
    with pytest.raises(InvalidEvaluationDataset):
        Reader("eval", frozenset({"no-slash"}))


def test_a_language_must_be_a_language_value(tmp_path: Path) -> None:
    case = _load(tmp_path, _dataset()).cases[0]

    with pytest.raises(InvalidEvaluationDataset, match="en or uk"):
        dataclasses.replace(case, question_language="en")
    with pytest.raises(InvalidEvaluationDataset, match="en or uk"):
        dataclasses.replace(case, evidence_language="uk")


@pytest.mark.parametrize(
    # The last one is Ukrainian Ї written as two characters, i and a diaeresis.
    "heading",
    ["Leave > Days ", " Leave > Days", "Leave > " + chr(0x0456) + chr(0x0308)],
)
def test_a_heading_has_one_spelling(heading: str) -> None:
    with pytest.raises(InvalidEvaluationDataset, match="NFC"):
        EvidenceReference("public/a.md", heading)


@pytest.mark.parametrize("control", ["\x1b[2J", "\x01", "\x7f", "\x00"])
def test_text_holds_no_control_characters(tmp_path: Path, control: str) -> None:
    case = _case("leave-dev", "dev", question=f"How many{control} days?")

    with pytest.raises(InvalidEvaluationDataset, match="question"):
        _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))


def test_text_may_hold_line_breaks_and_tabs(tmp_path: Path) -> None:
    case = _case("leave-dev", "dev", question="How many\n\tdays?")

    _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))


def test_a_version_beyond_the_limit_is_refused(tmp_path: Path) -> None:
    big = MAX_VERSION + 1
    with pytest.raises(InvalidEvaluationDataset, match="version"):
        _load(tmp_path, _dataset(version=big, parent_version=big - 1))


def test_a_path_swapped_for_a_pipe_is_refused_without_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipe = tmp_path / "dataset.json"
    os.mkfifo(pipe)
    _write_log(tmp_path, versions={1: "b" * 64})
    # As if the path was a regular file when checked, then swapped.
    monkeypatch.setattr(Path, "is_file", lambda self: True)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]

    with pytest.raises(InvalidEvaluationDataset, match="not a regular file"):
        load_dataset(pipe, releases=tmp_path / "releases.json")


@pytest.mark.parametrize(
    "raw",
    [
        b'{"schema_version": 1, "name": ["ZQXJ"]}',
        b'{"schema_version": 1, "ZQXJ": 1}',
        b'{"cases": [{"question": "ZQXJ"}]} trailing',
    ],
)
def test_no_error_links_to_an_error_that_holds_the_text(
    tmp_path: Path, raw: bytes
) -> None:
    path = tmp_path / "dataset.json"
    path.write_bytes(raw)
    _write_log(tmp_path, versions={1: file_sha256(path)})

    with pytest.raises(InvalidEvaluationDataset) as caught:
        load_dataset(path, releases=tmp_path / "releases.json")

    assert caught.value.__context__ is None
    assert caught.value.__cause__ is None


def test_a_case_rule_error_links_to_no_earlier_error(tmp_path: Path) -> None:
    case = _case("leave-dev", "dev", reader={"subject": "eval", "groups": ["x"]})

    with pytest.raises(InvalidEvaluationDataset, match=r"cases\.0") as caught:
        _load(tmp_path, _dataset(cases=[case, _case("leave-test", "test")]))

    assert caught.value.__context__ is None


# Errors never repeat what a case says.

MARKER = "ZQXJ"


def _plant(document: dict[str, Any], path: tuple[str | int, ...]) -> dict[str, Any]:
    planted = copy.deepcopy(document)
    target: Any = planted
    for part in path[:-1]:
        target = target[part]
    value = target[path[-1]]
    target[path[-1]] = f"{MARKER}{value}" if isinstance(value, str) else MARKER
    return planted


_PLANTABLE = [
    ("cases", 0, "question"),
    ("cases", 0, "id"),
    ("cases", 0, "family"),
    ("cases", 0, "split"),
    ("cases", 0, "reviewer"),
    ("cases", 0, "kind"),
    ("cases", 0, "expected_evidence", 0, "heading"),
    ("cases", 0, "expected_evidence", 0, "document"),
    ("cases", 0, "claims", 0, "text"),
    ("cases", 0, "reader", "subject"),
    ("cases", 0, "reader", "groups", 0),
    ("cases", 0, "origin", "method"),
    ("name",),
    ("dataset_id",),
    ("created_on",),
    ("corpus", "name"),
    ("corpus", "manifest_sha256"),
]


@settings(max_examples=60, deadline=None)
@given(
    path=st.sampled_from(_PLANTABLE),
    noise=st.text(min_size=0, max_size=40),
)
def test_no_error_repeats_a_planted_value(
    tmp_path_factory: pytest.TempPathFactory, path: tuple[str | int, ...], noise: str
) -> None:
    directory = tmp_path_factory.mktemp("planted")
    document = _plant(_dataset(), path)
    target: Any = document
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = target[path[-1]] + noise

    error: InvalidEvaluationDataset | None = None
    try:
        _load(directory, document)
    except InvalidEvaluationDataset as caught:
        error = caught
    # A planted value may still be valid, such as a longer Question.
    if error is not None:
        assert MARKER not in str(error)
        assert error.__cause__ is None
        assert error.__context__ is None
