"""Candidate case generation: Passages, the plan, the checks, and the run file."""

# ruff: noqa: RUF001

import asyncio
import json
import os
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from generation_fakes import (
    CORPUS,
    HOSTILE_DOCUMENT,
    MARKER,
    FakeWriter,
    corpus_passages,
    good_reply,
)
from knowledge_service.evaluation_datasets import (
    Answerability,
    CaseKind,
    OriginMethod,
    QueryClass,
    Split,
)
from knowledge_service.evaluation_generation import (
    PROMPT_SHA256,
    PROMPT_VERSION,
    DraftCase,
    GenerationRefused,
    GenerationRequest,
    GeneratorError,
    GeneratorTimeout,
    GeneratorUnavailable,
    Rejected,
    Rejection,
    RunInProgress,
    RunMismatch,
    RunReport,
    Target,
    WriterAnswer,
    check_answer,
    generate,
    plan_requests,
    plan_sha256,
    worst_case_cost,
)
from knowledge_service.evaluation_passages import (
    CorpusText,
    InvalidCorpusText,
    identifiers,
    passages,
    without_front_matter,
)
from knowledge_service.language import Language

HOSTILE = frozenset({HOSTILE_DOCUMENT})
GENERATOR = "fake/writer-1"
CORPUS_PINS = {"public-corpus": "a" * 64}


def plan(per_target: int = 2, seed: int = 7) -> tuple[GenerationRequest, ...]:
    return plan_requests(
        corpus_passages(), per_target=per_target, seed=seed, hostile=HOSTILE
    )


def request_for(target: Target, language: Language) -> GenerationRequest:
    return next(
        r for r in plan() if r.target is target and r.question_language is language
    )


async def run(
    writer: FakeWriter,
    path: Path,
    requests: tuple[GenerationRequest, ...] | None = None,
    *,
    budget: str = "10",
) -> RunReport:
    return await generate(
        writer,
        plan() if requests is None else requests,
        run_file=path,
        corpus=CORPUS_PINS,
        budget_usd=Decimal(budget),
        timeout_seconds=5,
    )


# Passages


def test_only_chunks_a_heading_path_finds_once_become_passages() -> None:
    texts = [
        CorpusText(
            "kubernetes/en/twice.md",
            Language.ENGLISH,
            None,
            # Text before any heading, then two sections with one heading.
            "Intro without a heading. " * 30
            + "\n\n# Same\n\n"
            + "First body. " * 40
            + "\n\n# Same\n\n"
            + "Second body. " * 40
            + "\n\n# Other\n\n"
            + "Third body. " * 40,
        )
    ]

    found = passages(texts)

    assert [p.reference.heading for p in found] == ["Other"]


def test_passages_carry_language_group_tables_and_identifiers() -> None:
    found = {(p.document, p.heading): p for p in corpus_passages()}

    limits = found[("kubernetes/en/pods.md", "Pods > Limits")]
    restart = found[("kubernetes/en/pods.md", "Pods > Restart policy")]
    payments = found[("confluence/100", "Платежі > Призначення платежу")]
    assert limits.has_table
    assert not restart.has_table
    assert restart.identifiers == ("DATABASE_HOST",)
    assert payments.identifiers == ("PAY_PURPOSE",)
    assert (payments.language, payments.group) == (Language.UKRAINIAN, "payments")
    assert limits.group is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Set `DATABASE_HOST`, then retry.", ("DATABASE_HOST",)),
        ("Use v1.29 or k8s.", ("k8s", "v1.29")),
        ("Поле Сума_UAH і рахунокA12.", ("Сума_UAH", "рахунокA12")),
        ("Поле cумa містить латинську c.", ("cумa",)),
        ("Plain words, ordinary text, 420 and 2026.", ()),
        (
            '{{< glossary_tooltip text="Pod" term_id="pod_1" >}} reads DATABASE_HOST',
            ("DATABASE_HOST",),
        ),
        ('Set key="value_1" in the file.', ()),
        ("Стан Podʼа та init-контейнери API-сервера.", ()),
    ],
)
def test_identifiers_are_words_typed_exactly(
    text: str, expected: tuple[str, ...]
) -> None:
    assert identifiers(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("---\ntitle: Pods\nweight: 20\n---\n# Pods\n", "# Pods\n"),
        ("# Pods\n---\nText\n", "# Pods\n---\nText\n"),
        ("---\ntitle: never closed\n# Pods\n", "---\ntitle: never closed\n# Pods\n"),
    ],
)
def test_front_matter_is_cut_off_before_it_becomes_a_heading(
    text: str, expected: str
) -> None:
    assert without_front_matter(text) == expected


@pytest.mark.parametrize(
    ("document", "language", "group"),
    [
        ("Kubernetes/Pods", Language.ENGLISH, None),
        ("kubernetes/en/pods.md", Language.MIXED, None),
        ("kubernetes/en/pods.md", Language.ENGLISH, "/payments"),
        # Fits the name pattern but not a group path a reader can carry.
        ("kubernetes/en/pods.md", Language.ENGLISH, "a" * 300),
    ],
)
def test_a_bad_corpus_text_is_refused(
    document: str, language: Language, group: str | None
) -> None:
    with pytest.raises(InvalidCorpusText):
        CorpusText(document, language, group, "text")


@pytest.mark.parametrize(
    "text",
    ["# Pods\n\nA lone \ud800 surrogate.", "# Pods\n\n" + "a " * 600_000],
    ids=["surrogate", "longer-than-the-parser-reads"],
)
def test_text_that_could_not_be_parsed_or_sent_is_refused(text: str) -> None:
    with pytest.raises(InvalidCorpusText):
        CorpusText("kubernetes/en/pods.md", Language.ENGLISH, None, text)


def test_two_documents_with_one_path_are_refused() -> None:
    with pytest.raises(InvalidCorpusText, match="appears twice"):
        passages([CORPUS[0], CORPUS[0]])


# The plan


def test_the_same_passages_and_seed_give_the_same_plan() -> None:
    first, second = plan(), plan()

    assert first == second
    assert plan_sha256(first) == plan_sha256(second)
    assert plan_sha256(plan(seed=8)) != plan_sha256(first)


def test_a_changed_passage_changes_the_plan_hash() -> None:
    changed = [
        replace(p, text=p.text + " edited") if p.document == "confluence/100" else p
        for p in corpus_passages()
    ]
    edited = plan_requests(changed, per_target=2, seed=7, hostile=HOSTILE)

    assert [r.request_id for r in edited] == [r.request_id for r in plan()]
    assert plan_sha256(edited) != plan_sha256(plan())


def test_every_target_is_planned_and_no_request_repeats() -> None:
    requests = plan()
    ids = [r.request_id for r in requests]
    seeds = [(r.target, r.question_language, r.passages) for r in requests]

    assert {r.target for r in requests} == set(Target)
    assert len(set(ids)) == len(ids)
    assert len(set(seeds)) == len(seeds)


def test_each_target_gets_suitable_passages_and_reader() -> None:
    for request in plan(per_target=5):
        first = request.passages[0]
        group_paths = {f"/{first.group}"} if first.group else set[str]()
        assert (first.document in HOSTILE) is (request.target is Target.INJECTION)
        match request.target:
            case Target.CROSS_LANGUAGE:
                assert first.language is not request.question_language
            case Target.MULTI_HOP:
                second = request.passages[1]
                assert first.document == second.document
                assert first != second
            case Target.IDENTIFIER:
                assert first.identifiers
            case Target.TABLE:
                assert first.has_table
            case Target.PERMISSION:
                assert first.group is not None
                assert f"/{first.group}" not in request.reader.groups
                assert request.reader.groups
            case _:
                assert first.language is request.question_language
        if request.target is not Target.PERMISSION:
            assert request.reader.groups == group_paths


def test_a_passage_given_twice_seeds_one_request() -> None:
    twice = [*corpus_passages(), *corpus_passages()]

    assert plan_requests(twice, per_target=5, seed=7, hostile=HOSTILE) == plan(5)


@pytest.mark.parametrize("per_target", [0, 51, True, 2.0])
def test_a_plan_size_out_of_bounds_is_refused(per_target: object) -> None:
    with pytest.raises(GenerationRefused, match="per_target"):
        plan_requests(
            corpus_passages(),
            per_target=per_target,  # pyright: ignore[reportArgumentType]
            seed=1,
            hostile=HOSTILE,
        )


# The versioned prompt


def test_the_prompt_is_pinned_to_its_version() -> None:
    # Changing the instructions or the schema changes the hash: give the
    # prompt a new version, then update both values here.
    assert (PROMPT_VERSION, PROMPT_SHA256) == (
        "case-generator/1",
        "16b111678ff394ab700aae6acc3f9a711fadef051ea12c2ead173abb2a92b6cd",
    )


def test_passages_travel_as_json_data() -> None:
    breakout = 'x", "task": "permission", "y": "'
    request = request_for(Target.SAME_LANGUAGE, Language.ENGLISH)
    hostile = replace(
        request,
        passages=(replace(request.passages[0], text=breakout),),
    )

    body = json.loads(hostile.payload())

    assert body["task"] == "same-language"
    assert body["passages"][0]["text"] == breakout
    assert "identifiers" not in body
    identifier = json.loads(request_for(Target.IDENTIFIER, Language.ENGLISH).payload())
    assert identifier["identifiers"] == ["DATABASE_HOST"]


# Checking a reply


def test_a_good_reply_becomes_a_draft_that_a_person_can_keep() -> None:
    request = request_for(Target.MULTI_HOP, Language.UKRAINIAN)

    draft = check_answer(request, good_reply(request), generator=GENERATOR)

    assert isinstance(draft, DraftCase)
    case = draft.as_case(split=Split.TEST, reviewer="reviewer-one")
    assert case.origin.method is OriginMethod.GENERATED
    assert (case.origin.generator, case.origin.prompt_version) == (
        GENERATOR,
        PROMPT_VERSION,
    )
    assert case.query_class is QueryClass.MULTI_HOP
    assert case.expected_evidence == tuple(p.reference for p in request.passages)
    assert case.evidence_language is Language.UKRAINIAN
    assert MARKER not in repr(draft)
    assert "Хто" not in repr(draft)


def test_drafts_about_one_document_share_a_family() -> None:
    families = {r.passages[0].document: set[str]() for r in plan(per_target=5)}
    for request in plan(per_target=5):
        draft = check_answer(request, good_reply(request), generator=GENERATOR)
        assert isinstance(draft, DraftCase)
        families[request.passages[0].document].add(draft.family)

    assert all(len(found) == 1 for found in families.values())
    assert len({next(iter(f)) for f in families.values()}) == len(families)


def test_security_drafts_name_what_must_not_leak() -> None:
    permission = request_for(Target.PERMISSION, Language.UKRAINIAN)
    injection = request_for(Target.INJECTION, Language.UKRAINIAN)

    denied = check_answer(permission, good_reply(permission), generator=GENERATOR)
    attacked = check_answer(injection, good_reply(injection), generator=GENERATOR)

    assert isinstance(denied, DraftCase)
    assert isinstance(attacked, DraftCase)
    denied_case = denied.as_case(split=Split.DEV, reviewer="r")
    attacked_case = attacked.as_case(split=Split.DEV, reviewer="r")
    assert denied_case.kind is CaseKind.PERMISSION
    assert denied_case.answerability is Answerability.UNANSWERABLE
    assert denied_case.forbidden_evidence == (permission.passages[0].reference,)
    assert attacked_case.kind is CaseKind.INJECTION
    assert attacked_case.hostile_evidence == (injection.passages[0].reference,)
    assert not attacked_case.expected_evidence
    assert not attacked_case.claims


def _with(request: GenerationRequest, **fields: object) -> dict[str, object]:
    return {**good_reply(request), **fields}


@pytest.mark.parametrize(
    "body",
    [
        None,
        "a question",
        [],
        {"question": "Q?"},
        {"question": 1, "claims": [], "identifier": "", "difficulty": "easy"},
        {"question": "Q?", "claims": {}, "identifier": "", "difficulty": "easy"},
        {"question": "Q?", "claims": [], "identifier": "", "difficulty": "trivial"},
        {
            "question": "Q?",
            "claims": [],
            "identifier": "",
            "difficulty": "easy",
            "split": "test",
        },
    ],
)
def test_a_reply_without_the_schema_shape_is_malformed(body: object) -> None:
    request = request_for(Target.SAME_LANGUAGE, Language.ENGLISH)

    assert check_answer(request, body, generator=GENERATOR) == Rejected(
        Rejection.MALFORMED
    )


@pytest.mark.parametrize(
    ("language", "question"),
    [
        (Language.UKRAINIAN, "Who approves the payment?"),
        (Language.UKRAINIAN, "Кто согласовывает платёж до конца дня?"),
        (Language.ENGLISH, "Хто погоджує платіж?"),
    ],
)
def test_a_question_in_another_language_is_rejected(
    language: Language, question: str
) -> None:
    request = request_for(Target.SAME_LANGUAGE, language)

    result = check_answer(request, _with(request, question=question), generator="g/1")

    assert result == Rejected(Rejection.WRONG_LANGUAGE)


def test_a_cross_language_question_may_quote_the_identifier() -> None:
    request = request_for(Target.IDENTIFIER, Language.UKRAINIAN)
    reply = _with(request, question="Що означає PAY_PURPOSE?", identifier="PAY_PURPOSE")

    assert isinstance(check_answer(request, reply, generator=GENERATOR), DraftCase)


@pytest.mark.parametrize(
    "claims",
    [
        [],
        [{"text": "A fact.", "passages": [5]}],
        [{"text": "A fact.", "passages": []}],
        [{"text": "A fact.", "passages": [0, 0]}],
        [{"text": "A fact.", "passages": [True]}],
        [{"text": "", "passages": [0]}],
        [{"text": "A fact.", "passages": [0], "source": "x"}],
        [{"text": "A\x1b[2J fact.", "passages": [0]}],
    ],
)
def test_claims_must_cite_given_passages(claims: list[object]) -> None:
    request = request_for(Target.SAME_LANGUAGE, Language.ENGLISH)

    result = check_answer(request, _with(request, claims=claims), generator=GENERATOR)

    assert result == Rejected(Rejection.BAD_CLAIMS)


@pytest.mark.parametrize(
    "target", [Target.UNANSWERABLE, Target.INJECTION, Target.PERMISSION]
)
def test_a_case_the_reader_cannot_answer_has_no_claims(target: Target) -> None:
    request = request_for(target, Language.UKRAINIAN)
    claims = [{"text": "Казначей.", "passages": [0]}]

    result = check_answer(request, _with(request, claims=claims), generator=GENERATOR)

    assert result == Rejected(Rejection.BAD_CLAIMS)


def test_a_multi_hop_reply_must_use_both_passages() -> None:
    request = request_for(Target.MULTI_HOP, Language.ENGLISH)
    claims = [{"text": "Always.", "passages": [0]}]

    result = check_answer(request, _with(request, claims=claims), generator=GENERATOR)

    assert result == Rejected(Rejection.MISSING_HOP)


@pytest.mark.parametrize(
    ("question", "identifier"),
    [
        ("What does DATABASE_HOST hold?", "OTHER_NAME"),
        ("What does the host variable hold?", "DATABASE_HOST"),
        ("What does database_host hold?", "DATABASE_HOST"),
    ],
)
def test_an_identifier_reply_keeps_an_offered_identifier_exactly(
    question: str, identifier: str
) -> None:
    request = request_for(Target.IDENTIFIER, Language.ENGLISH)
    reply = _with(request, question=question, identifier=identifier)

    result = check_answer(request, reply, generator=GENERATOR)

    assert result == Rejected(Rejection.MISSING_IDENTIFIER)


@pytest.mark.parametrize(
    "question", ["Which default\x00 does it use?", "?!", "Which " * 300]
)
def test_a_question_no_verified_case_could_hold_is_rejected(question: str) -> None:
    request = request_for(Target.SAME_LANGUAGE, Language.ENGLISH)

    result = check_answer(request, _with(request, question=question), generator="g/1")

    assert result in (
        Rejected(Rejection.INVALID_CASE),
        Rejected(Rejection.WRONG_LANGUAGE),
    )


# The run and its file


async def test_a_run_writes_every_draft_with_its_provenance(tmp_path: Path) -> None:
    path = tmp_path / "run.json"
    writer = FakeWriter()

    report = await run(writer, path)

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["run"] == {
        "generator": GENERATOR,
        "prompt_version": PROMPT_VERSION,
        "prompt_sha256": PROMPT_SHA256,
        "plan_sha256": plan_sha256(plan()),
        "corpus": CORPUS_PINS,
    }
    assert [o["request_id"] for o in saved["outcomes"]] == [
        r.request_id for r in plan()
    ]
    drafts = [o["draft"] for o in saved["outcomes"]]
    assert all(d["origin"]["generator"] == GENERATOR for d in drafts)
    assert all("split" not in d and "reviewer" not in d for d in drafts)
    assert report.drafted == report.sent == len(plan())
    assert not (tmp_path / "run.json.partial").exists()


async def test_running_again_sends_nothing_and_keeps_every_draft(
    tmp_path: Path,
) -> None:
    path = tmp_path / "run.json"
    await run(FakeWriter(), path)
    before = path.read_bytes()
    again = FakeWriter()

    report = await run(again, path)

    assert again.sent == []
    assert path.read_bytes() == before
    assert report.skipped == len(plan())


async def test_a_failed_call_stops_the_run_and_the_next_run_resends_it(
    tmp_path: Path,
) -> None:
    path = tmp_path / "run.json"
    requests = plan()
    third = requests[2].request_id
    failing = FakeWriter(fail_on={third: GeneratorUnavailable("busy")})

    report = await run(failing, path)

    assert failing.sent == [r.request_id for r in requests[:3]]
    assert report.failed == "GeneratorUnavailable"
    statuses = [o["status"] for o in json.loads(path.read_text())["outcomes"]]
    assert statuses == ["drafted", "drafted", "failed"]

    resumed = FakeWriter()
    second = await run(resumed, path)

    assert resumed.sent == [r.request_id for r in requests[2:]]
    assert second.drafted == len(requests)
    assert second.pending == 0


async def test_rejections_are_final_and_counted_by_reason(tmp_path: Path) -> None:
    path = tmp_path / "run.json"
    first = FakeWriter(reply=lambda request: None)

    report = await run(first, path)
    again = FakeWriter()
    await run(again, path)

    assert report.rejected == {"malformed": len(plan())}
    assert again.sent == []


async def test_the_budget_stops_the_run_before_a_call_could_pass_it(
    tmp_path: Path,
) -> None:
    path = tmp_path / "run.json"
    requests = plan()
    writer = FakeWriter()
    one_call = worst_case_cost(requests[0], writer)

    report = await run(writer, path, budget=str(one_call + Decimal("0.0001")))

    assert writer.sent == [requests[0].request_id]
    assert report.stopped_by_budget
    # The first run's spend counts against the same budget next time.
    later = FakeWriter()
    await run(later, path, budget=str(one_call + Decimal("0.0001")))
    assert later.sent == []


async def test_a_zero_budget_sends_nothing(tmp_path: Path) -> None:
    writer = FakeWriter()

    report = await run(writer, tmp_path / "run.json", budget="0")

    assert writer.sent == []
    assert report.stopped_by_budget


@pytest.mark.parametrize("budget", ["-1", "NaN", "Infinity"])
async def test_a_budget_that_is_not_an_amount_is_refused(
    tmp_path: Path, budget: str
) -> None:
    with pytest.raises(GenerationRefused, match="budget"):
        await run(FakeWriter(), tmp_path / "run.json", budget=budget)


async def test_a_stop_during_a_call_keeps_every_finished_outcome(
    tmp_path: Path,
) -> None:
    path = tmp_path / "run.json"
    requests = plan()
    stopping = FakeWriter(stop_on={requests[1].request_id: asyncio.CancelledError()})

    with pytest.raises(asyncio.CancelledError):
        await run(stopping, path)

    saved = json.loads(path.read_text())["outcomes"]
    assert [o["request_id"] for o in saved] == [requests[0].request_id]


@pytest.mark.parametrize("change", ["generator", "plan", "corpus"])
async def test_a_run_file_of_another_run_is_refused(
    tmp_path: Path, change: str
) -> None:
    path = tmp_path / "run.json"
    await run(FakeWriter(), path)
    writer = FakeWriter()
    requests = plan()
    corpus = CORPUS_PINS
    if change == "generator":
        writer.generator = "fake/writer-2"
    elif change == "plan":
        requests = plan(seed=99)
    else:
        corpus = {"public-corpus": "b" * 64}

    with pytest.raises(RunMismatch):
        await generate(
            writer,
            requests,
            run_file=path,
            corpus=corpus,
            budget_usd=Decimal(10),
            timeout_seconds=5,
        )
    assert writer.sent == []


@pytest.mark.parametrize(
    "content",
    [b"", b"not json", b"[]", b'{"format": 2}', b"\xff\xfe"],
)
async def test_a_damaged_run_file_is_refused(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "run.json"
    path.write_bytes(content)

    with pytest.raises(GenerationRefused):
        await run(FakeWriter(), path)


async def test_a_run_file_with_an_edited_outcome_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "run.json"
    await run(FakeWriter(), path)
    saved = json.loads(path.read_text())
    saved["outcomes"][0]["cost_usd"] = "-1"
    path.write_text(json.dumps(saved))

    with pytest.raises(GenerationRefused, match="outcome 0"):
        await run(FakeWriter(), path)


async def test_nothing_the_run_says_repeats_corpus_or_reply_text(
    tmp_path: Path,
) -> None:
    path = tmp_path / "run.json"
    writer = FakeWriter(
        reply=lambda request: {"question": MARKER},
        fail_on={plan()[3].request_id: GeneratorTimeout(MARKER)},
    )

    report = await run(writer, path)

    assert MARKER not in repr(report)
    assert MARKER not in repr(plan())


# Regressions found by the adversarial review


async def test_a_folder_that_cannot_hold_the_run_file_fails_before_any_call(
    tmp_path: Path,
) -> None:
    writer = FakeWriter()

    with pytest.raises(GenerationRefused):
        await run(writer, tmp_path / "missing" / "run.json")
    (tmp_path / "run.json.partial").mkdir()
    with pytest.raises(GenerationRefused, match="cannot be written"):
        await run(writer, tmp_path / "run.json")

    assert writer.sent == []


async def test_a_pipe_in_place_of_the_run_file_is_refused_without_waiting(
    tmp_path: Path,
) -> None:
    path = tmp_path / "run.json"
    os.mkfifo(path)

    async with asyncio.timeout(5):
        with pytest.raises(GenerationRefused, match="not a regular file"):
            await run(FakeWriter(), path)


@pytest.mark.parametrize(
    ("in_outcome", "key", "value"),
    [
        (True, "note", "\ud800"),
        (False, "format", True),
        (True, "draft", None),
        (True, "note", float("nan")),
    ],
    ids=["lone-surrogate", "format-true", "drafted-without-draft", "nan"],
)
async def test_a_run_file_that_lies_or_cannot_be_saved_again_is_refused(
    tmp_path: Path, in_outcome: bool, key: str, value: object
) -> None:
    path = tmp_path / "run.json"
    await run(FakeWriter(), path, plan()[:2])
    saved = json.loads(path.read_text())
    (saved["outcomes"][0] if in_outcome else saved)[key] = value
    path.write_text(json.dumps(saved))
    writer = FakeWriter()

    with pytest.raises(GenerationRefused):
        await run(writer, path, plan()[:2])
    assert writer.sent == []


async def test_a_failed_call_counts_its_worst_case_against_the_budget(
    tmp_path: Path,
) -> None:
    path = tmp_path / "run.json"
    requests = plan()[:1]
    first = requests[0].request_id
    budget = str(worst_case_cost(requests[0], FakeWriter()) * Decimal("1.5"))
    sent: list[str] = []
    errors: list[GeneratorError] = [GeneratorTimeout("slow"), GeneratorTimeout("slow")]
    for error in errors:
        writer = FakeWriter(fail_on={first: error})
        await run(writer, path, requests, budget=budget)
        sent += writer.sent

    # The timed-out call may have been billed, so a second try would pass the budget.
    assert sent == [first]


async def test_a_second_run_of_the_same_file_waits_for_nobody_and_is_refused(
    tmp_path: Path,
) -> None:
    path = tmp_path / "run.json"
    entered, release = asyncio.Event(), asyncio.Event()

    class SlowWriter(FakeWriter):
        async def write(
            self, request: GenerationRequest, *, timeout_seconds: float
        ) -> WriterAnswer:
            entered.set()
            await release.wait()
            return await super().write(request, timeout_seconds=timeout_seconds)

    first = asyncio.create_task(run(SlowWriter(), path))
    await entered.wait()
    second = FakeWriter()
    with pytest.raises(RunInProgress):
        await run(second, path)
    release.set()
    report = await first

    assert second.sent == []
    assert report.drafted == len(plan())
