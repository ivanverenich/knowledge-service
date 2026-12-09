"""Human review of drafts: verdicts, machine checks, split, and release."""

import json
import os
import tempfile
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from generation_fakes import (
    HOSTILE_DOCUMENT,
    MARKER,
    FakeWriter,
    corpus_passages,
)
from knowledge_service.evaluation_datasets import (
    CaseKind,
    CorpusPin,
    EvaluationCase,
    InvalidEvaluationDataset,
    Reader,
    Split,
    SplitLeakage,
    load_dataset,
)
from knowledge_service.evaluation_generation import generate, plan_requests
from knowledge_service.evaluation_review import (
    TEST_SHARE_PERCENT,
    Check,
    Entry,
    EvidenceMismatch,
    InvalidReview,
    LoadedDraft,
    Review,
    StaleReview,
    Verdict,
    extend_review,
    load_drafts,
    load_review,
    new_review,
    of_corpus,
    release_dataset,
    save_review,
    seeds,
    select_cases,
    split_for,
    worksheet,
)

CORPUS = CorpusPin("fake-corpus", "a" * 64)
HOSTILE = frozenset({HOSTILE_DOCUMENT})
TODAY = date(2026, 12, 7)


async def run_file(folder: Path, *, seed: int = 7) -> Path:
    """A real run file: the fake writer answers every request of a plan."""
    path = folder / f"fake-corpus-seed{seed}-n1.json"
    requests = plan_requests(
        corpus_passages(), per_target=1, seed=seed, hostile=HOSTILE
    )
    await generate(
        FakeWriter(),
        requests,
        run_file=path,
        corpus={CORPUS.name: CORPUS.manifest_sha256},
        budget_usd=Decimal(10),
        timeout_seconds=5,
    )
    return path


def judged(review: Review, verdict: Verdict, *drafts: str) -> Review:
    """The review with every check of the named drafts set to `verdict`."""
    entries = tuple(
        replace(entry, verdicts=dict.fromkeys(Check, verdict))
        if entry.draft in drafts
        else entry
        for entry in review.entries
    )
    return replace(review, entries=entries)


def prepared(drafts: tuple[LoadedDraft, ...]) -> Review:
    review, _, _ = extend_review(new_review(CORPUS.name, "reviewer-one"), drafts)
    return review


def ids(drafts: tuple[LoadedDraft, ...], target: str) -> list[str]:
    return [d.draft.draft_id for d in drafts if d.draft.target == target]


# Reading drafts back


async def test_every_draft_of_a_run_is_read_back_with_its_run_name(
    tmp_path: Path,
) -> None:
    drafts = load_drafts(await run_file(tmp_path))

    assert drafts
    assert {d.run for d in drafts} == {"fake-corpus-seed7-n1"}
    assert all(d.case_id == f"fake-corpus-seed7-n1-{d.draft.draft_id}" for d in drafts)
    assert all(d.corpus == {CORPUS.name: CORPUS.manifest_sha256} for d in drafts)
    assert len({d.sha256 for d in drafts}) == len(drafts)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("kind", "standard"),
        ("answerability", "answerable"),
        ("question", ""),
        ("target", "something-else"),
        ("reviewer", "someone"),
    ],
)
async def test_a_hand_edited_draft_is_refused(
    tmp_path: Path, field: str, value: str
) -> None:
    path = await run_file(tmp_path)
    document = json.loads(path.read_text(encoding="utf-8"))
    draft = next(
        o["draft"] for o in document["outcomes"] if o["request_id"].startswith("perm")
    )
    draft[field] = value
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(InvalidReview) as raised:
        load_drafts(path)

    assert MARKER not in str(raised.value)
    assert raised.value.__context__ is None


async def test_a_request_id_that_is_not_a_name_is_refused_quietly(
    tmp_path: Path,
) -> None:
    path = await run_file(tmp_path)
    document = json.loads(path.read_text(encoding="utf-8"))
    document["outcomes"][0]["request_id"] = f"{MARKER} question?"
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(InvalidReview) as raised:
        load_drafts(path)

    assert MARKER not in str(raised.value)


@pytest.mark.parametrize(
    "content", [b"", b"[]", b"{", b'{"format": 1}', b"\xff", b'{"a": NaN}']
)
def test_a_damaged_run_file_is_refused(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "broken.json"
    path.write_bytes(content)

    with pytest.raises(InvalidReview):
        load_drafts(path)


def test_a_pipe_in_place_of_a_run_file_is_refused_without_waiting(
    tmp_path: Path,
) -> None:
    path = tmp_path / "pipe.json"
    os.mkfifo(path)

    with pytest.raises(InvalidReview, match="not a regular file"):
        load_drafts(path)


async def test_every_draft_traces_back_to_the_document_it_was_made_from(
    tmp_path: Path,
) -> None:
    requests = plan_requests(corpus_passages(), per_target=1, seed=7, hostile=HOSTILE)
    drafts = load_drafts(await run_file(tmp_path))
    made_from = seeds(corpus_passages())

    seeded = {r.request_id: r.passages[0].document for r in requests}
    assert {d.draft.draft_id: made_from[d.draft.family] for d in drafts} == {
        d.draft.draft_id: seeded[d.draft.draft_id] for d in drafts
    }


async def test_only_drafts_of_the_chosen_corpus_are_reviewed(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    public = [p for p in corpus_passages() if p.document.startswith("kubernetes/")]

    chosen = of_corpus(drafts, public)

    assert chosen
    assert len(chosen) < len(drafts)
    assert {seeds(public)[d.draft.family] for d in chosen} == {"kubernetes/en/pods.md"}
    unanswerable = [d for d in chosen if d.draft.target == "unanswerable"]
    assert unanswerable  # no evidence, yet traced by its family


# Preparing the review


async def test_preparing_adds_a_todo_entry_once_per_draft(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))

    review, added, reset = extend_review(new_review(CORPUS.name, "ivan"), drafts)
    again, added_again, reset_again = extend_review(review, drafts)

    assert (added, reset) == (len(drafts), 0)
    assert (added_again, reset_again) == (0, 0)
    assert again == review
    assert all(v is Verdict.TODO for e in review.entries for v in e.verdicts.values())
    assert [e.family for e in review.entries] == [d.draft.family for d in drafts]


async def test_preparing_again_keeps_every_verdict_and_family(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    first = drafts[0].draft.draft_id
    review = judged(prepared(drafts), Verdict.PASS, first)
    review = replace(
        review,
        entries=(replace(review.entries[0], family="pods-basics"), *review.entries[1:]),
    )

    again, added, reset = extend_review(review, drafts)

    assert again == review
    assert (added, reset) == (0, 0)


async def test_a_changed_draft_starts_again_from_todo(tmp_path: Path) -> None:
    path = await run_file(tmp_path)
    drafts = load_drafts(path)
    review = judged(prepared(drafts), Verdict.PASS, drafts[0].draft.draft_id)
    document = json.loads(path.read_text(encoding="utf-8"))
    document["outcomes"][0]["draft"]["difficulty"] = "hard"
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    changed = load_drafts(path)

    with pytest.raises(StaleReview, match="changed after it was reviewed"):
        select_cases(review, changed, corpus=CORPUS, passages=corpus_passages())
    again, added, reset = extend_review(review, changed)

    assert (added, reset) == (0, 1)
    assert not again.entries[0].kept
    assert again.entries[0].draft_sha256 == changed[0].sha256


async def test_the_review_file_round_trips(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    review = judged(prepared(drafts), Verdict.FAIL, drafts[1].draft.draft_id)
    path = tmp_path / "review.json"

    save_review(path, review)

    assert load_review(path) == review


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("natural", "ok"),
        ("family", "Not A Name"),
        ("draft_sha256", "x"),
        (MARKER, "pass"),
        ("split", None),
        ("run", "\ud800"),
        ("draft", f"{MARKER} question"),
    ],
)
async def test_a_damaged_review_entry_is_refused_quietly(
    tmp_path: Path, key: str, value: str | None
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    path = tmp_path / "review.json"
    save_review(path, prepared(drafts))
    document = json.loads(path.read_text(encoding="utf-8"))
    if value is None:
        del document["entries"][0][key]
    else:
        document["entries"][0][key] = value
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(InvalidReview) as raised:
        load_review(path)

    assert MARKER not in str(raised.value)


async def test_a_draft_reviewed_twice_is_refused(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    path = tmp_path / "review.json"
    save_review(path, prepared(drafts))
    document = json.loads(path.read_text(encoding="utf-8"))
    document["entries"].append(document["entries"][0])
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(InvalidReview, match="reviewed twice"):
        load_review(path)


# The worksheet


async def test_the_worksheet_shows_each_pending_draft_beside_its_evidence(
    tmp_path: Path,
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    done = drafts[0].draft.draft_id
    review = judged(prepared(drafts), Verdict.PASS, done)

    sheet = worksheet(review, drafts, corpus_passages())

    assert f"{len(drafts) - 1} drafts to review." in sheet
    assert f"/ {done}\n" not in sheet
    assert "Хто погоджує платіж" in sheet
    assert MARKER in sheet  # the Passage text a person must read
    assert "Forbidden 0:" in sheet
    assert "Hostile 0:" in sheet
    assert "- Made from: `confluence/200`" in sheet


def test_passage_text_cannot_close_its_own_fence() -> None:
    from knowledge_service.evaluation_review import (
        _fenced,  # pyright: ignore[reportPrivateUsage]
    )

    lines = _fenced("before\n`````\n## Not a heading")

    assert lines[0] == "``````text"
    assert lines[-1] == "``````"


# From verdicts to cases


async def test_only_drafts_with_six_passing_checks_become_cases(
    tmp_path: Path,
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    keep, drop, *rest = [d.draft.draft_id for d in drafts]
    review = judged(judged(prepared(drafts), Verdict.PASS, keep), Verdict.FAIL, drop)
    one_short = replace(
        review.entries[2],
        verdicts={**dict.fromkeys(Check, Verdict.PASS), Check.SPLIT: Verdict.TODO},
    )
    review = replace(
        review, entries=(*review.entries[:2], one_short, *review.entries[3:])
    )

    selection = select_cases(review, drafts, corpus=CORPUS, passages=corpus_passages())

    assert [c.case_id for c in selection.cases] == [f"fake-corpus-seed7-n1-{keep}"]
    assert selection.cases[0].reviewer == "reviewer-one"
    assert selection.cases[0].split is split_for(selection.cases[0].family)
    assert (selection.dropped, selection.todo) == (1, len(rest))


async def test_every_target_can_be_kept_when_its_evidence_fits_its_reader(
    tmp_path: Path,
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    review = judged(prepared(drafts), Verdict.PASS, *[d.draft.draft_id for d in drafts])

    selection = select_cases(review, drafts, corpus=CORPUS, passages=corpus_passages())

    assert len(selection.cases) == len(drafts)
    kinds = {case.kind for case in selection.cases}
    assert kinds == {CaseKind.STANDARD, CaseKind.PERMISSION, CaseKind.INJECTION}


async def test_a_family_the_reviewer_gives_moves_the_case_with_it(
    tmp_path: Path,
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    first = drafts[0].draft.draft_id
    review = judged(prepared(drafts), Verdict.PASS, first)
    review = replace(
        review,
        entries=(
            replace(review.entries[0], family="pods-restarts"),
            *review.entries[1:],
        ),
    )

    case = select_cases(
        review, drafts, corpus=CORPUS, passages=corpus_passages()
    ).cases[0]

    assert case.family == "pods-restarts"
    assert case.split is split_for("pods-restarts")


@pytest.mark.parametrize(
    ("target", "reader", "message"),
    [
        (
            "same-language",
            Reader("evaluation-reader", frozenset({"/other"})),
            "must see",
        ),
        (
            "permission",
            Reader("evaluation-reader", frozenset({"/treasury"})),
            "must not",
        ),
        ("injection", Reader("evaluation-reader"), "must see"),
    ],
)
async def test_evidence_the_reader_contradicts_is_refused(
    tmp_path: Path, target: str, reader: Reader, message: str
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    # A Ukrainian draft: its evidence belongs to a group.
    chosen = next(
        d
        for d in drafts
        if d.draft.target == target and d.draft.question_language == "uk"
    )
    edited = tuple(
        replace(d, draft=replace(d.draft, reader=reader)) if d is chosen else d
        for d in drafts
    )
    review = judged(prepared(edited), Verdict.PASS, chosen.draft.draft_id)

    with pytest.raises(EvidenceMismatch, match=message) as raised:
        select_cases(review, edited, corpus=CORPUS, passages=corpus_passages())

    assert chosen.case_id in str(raised.value)


async def test_evidence_the_corpus_no_longer_holds_is_refused(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    chosen = next(d for d in drafts if d.draft.target == "same-language")
    review = judged(prepared(drafts), Verdict.PASS, chosen.draft.draft_id)
    # The Document is still there, but its heading was renamed since.
    gone = chosen.draft.expected_evidence[0]
    passages = [p for p in corpus_passages() if p.reference != gone]

    with pytest.raises(EvidenceMismatch, match="finds no Passage"):
        select_cases(review, drafts, corpus=CORPUS, passages=passages)


async def test_two_families_expecting_one_chunk_are_refused(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    first = next(d for d in drafts if d.draft.expected_evidence)
    # A second draft about the same Chunk, from another run of the plan.
    twin = replace(first, draft=replace(first.draft, draft_id="twin-en-001"))
    both = (*drafts, twin)
    review = judged(prepared(both), Verdict.PASS, first.draft.draft_id, "twin-en-001")
    split_apart = replace(
        review,
        entries=tuple(
            replace(e, family="another-family") if e.draft == "twin-en-001" else e
            for e in review.entries
        ),
    )

    with pytest.raises(SplitLeakage, match="give them one family"):
        select_cases(split_apart, both, corpus=CORPUS, passages=corpus_passages())

    kept = select_cases(review, both, corpus=CORPUS, passages=corpus_passages())
    assert len({case.split for case in kept.cases}) == 1


async def test_two_kept_drafts_with_one_case_id_are_refused(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    first = drafts[0]
    # Run "r-same" + draft "language-en-001" spells the same ID as run "r" +
    # draft "same-language-en-001".
    twin = replace(
        first,
        run=f"{first.run}-same",
        draft=replace(first.draft, draft_id=first.draft.draft_id.removeprefix("same-")),
    )
    assert twin.case_id == first.case_id
    both = (*drafts, twin)
    review = judged(
        prepared(both), Verdict.PASS, first.draft.draft_id, twin.draft.draft_id
    )

    with pytest.raises(InvalidReview, match="another kept draft has case ID"):
        select_cases(review, both, corpus=CORPUS, passages=corpus_passages())


async def test_a_review_that_no_longer_fits_its_drafts_is_refused(
    tmp_path: Path,
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    review = judged(prepared(drafts), Verdict.PASS, drafts[0].draft.draft_id)

    with pytest.raises(StaleReview, match="no run file holds"):
        select_cases(review, drafts[1:], corpus=CORPUS, passages=corpus_passages())
    public = [p for p in corpus_passages() if p.document.startswith("kubernetes/")]
    from_payments = next(
        d.draft.draft_id for d in drafts if d.draft.family not in seeds(public)
    )
    with pytest.raises(EvidenceMismatch, match="made from another corpus"):
        select_cases(
            judged(prepared(drafts), Verdict.PASS, from_payments),
            drafts,
            corpus=CORPUS,
            passages=public,
        )
    with pytest.raises(StaleReview, match="another corpus version"):
        select_cases(
            review,
            drafts,
            corpus=CorpusPin(CORPUS.name, "b" * 64),
            passages=corpus_passages(),
        )
    with pytest.raises(InvalidReview, match="another corpus"):
        select_cases(
            replace(review, corpus="public-corpus"),
            drafts,
            corpus=CORPUS,
            passages=corpus_passages(),
        )


# The split


@given(st.text(min_size=1, max_size=40))
def test_a_family_always_gets_the_same_split(family: str) -> None:
    assert split_for(family) is split_for(family)


def test_about_three_in_ten_families_are_held_out() -> None:
    held_out = sum(split_for(f"family-{n}") is Split.TEST for n in range(2_000))

    assert abs(held_out / 2_000 - TEST_SHARE_PERCENT / 100) < 0.03


# Releasing


def cases_in_both_splits(drafts: tuple[LoadedDraft, ...]) -> tuple[EvaluationCase, ...]:
    """Kept cases with one family per case, chosen to land in both splits."""
    families = [f"family-{n}" for n in range(50)]
    test = next(f for f in families if split_for(f) is Split.TEST)
    dev = next(f for f in families if split_for(f) is Split.DEV)
    unanswerable = [d for d in drafts if d.draft.target == "unanswerable"]
    return tuple(
        replace(
            d.draft,
            draft_id=d.case_id,
            family=family,
            question=f"Question {n} for the release?",
        ).as_case(split=split_for(family), reviewer="reviewer-one")
        for n, (d, family) in enumerate(zip(unanswerable, (test, dev), strict=True))
    )


async def test_a_release_writes_a_version_the_loader_accepts(tmp_path: Path) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    folder, log = tmp_path / "private", tmp_path / "fake-corpus-cases.releases.json"

    released = release_dataset(
        cases,
        name="fake-corpus-cases",
        corpus=CORPUS,
        folder=folder,
        log=log,
        today=TODAY,
    )

    assert released is not None
    assert released.version == 1
    dataset = load_dataset(released.path, releases=log)
    assert dataset.cases == cases
    assert dataset.metadata.parent_version is None
    assert dataset.metadata.corpus == CORPUS
    assert MARKER not in log.read_text(encoding="utf-8")


async def test_a_release_makes_the_folders_it_needs(tmp_path: Path) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    log = tmp_path / "datasets" / "evaluation" / "log.json"

    released = release_dataset(
        cases,
        name="fake-corpus-cases",
        corpus=CORPUS,
        folder=tmp_path / "private" / "evaluation",
        log=log,
        today=TODAY,
    )

    assert released is not None
    assert load_dataset(released.path, releases=log).cases == cases


def test_nothing_kept_is_refused_before_any_write(tmp_path: Path) -> None:
    with pytest.raises(InvalidReview, match="nothing to release"):
        release_dataset(
            (),
            name="fake-corpus-cases",
            corpus=CORPUS,
            folder=tmp_path / "private",
            log=tmp_path / "log.json",
            today=TODAY,
        )

    assert list(tmp_path.iterdir()) == []


async def test_the_same_cases_are_not_released_twice(tmp_path: Path) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    where = {"folder": tmp_path / "private", "log": tmp_path / "log.json"}
    first = release_dataset(
        cases, name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )
    log_before = where["log"].read_bytes()

    again = release_dataset(
        cases, name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )

    assert first is not None
    assert again is None
    assert where["log"].read_bytes() == log_before


async def test_new_cases_become_the_next_version_and_the_old_one_stays(
    tmp_path: Path,
) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    where = {"folder": tmp_path / "private", "log": tmp_path / "log.json"}
    first = release_dataset(
        cases[:2], name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )
    assert first is not None
    first_bytes = first.path.read_bytes()
    more = (*cases, replace(cases[0], case_id="extra-case", question="One more?"))

    second = release_dataset(
        more, name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )

    assert second is not None
    assert second.version == 2
    assert first.path.read_bytes() == first_bytes
    old = load_dataset(first.path, releases=where["log"])
    new = load_dataset(second.path, releases=where["log"])
    assert new.metadata.parent_version == 1
    assert new.metadata.dataset_id == old.metadata.dataset_id


async def test_a_released_version_is_never_replaced(tmp_path: Path) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    folder = tmp_path / "private"
    first = release_dataset(
        cases,
        name="fake-corpus-cases",
        corpus=CORPUS,
        folder=folder,
        log=tmp_path / "log.json",
        today=TODAY,
    )
    assert first is not None
    before = first.path.read_bytes()

    # The log was lost, for example by switching branches.
    with pytest.raises(InvalidReview, match="exists but the log lists 0 versions"):
        release_dataset(
            cases,
            name="fake-corpus-cases",
            corpus=CORPUS,
            folder=folder,
            log=tmp_path / "elsewhere.json",
            today=date(2027, 1, 1),
        )

    assert first.path.read_bytes() == before
    assert not (tmp_path / "elsewhere.json").exists()


@pytest.mark.parametrize(
    "log",
    [
        {"releases": [{"version": 7, "sha256": "a" * 64}]},
        {"releases": [{"version": 1, "sha256": "zz"}]},
        {
            "releases": [
                {"version": 1, "sha256": "a" * 64},
                {"version": 2, "sha256": "a" * 64},
            ]
        },
        {"releases": []},
        {"dataset_id": "nope"},
        {"dataset_id": "\udfff"},
    ],
)
async def test_a_damaged_release_log_writes_nothing(
    tmp_path: Path, log: dict[str, object]
) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    document = {
        "dataset_id": "00000000-0000-4000-8000-000000000000",
        "name": "fake-corpus-cases",
        "releases": [{"version": 1, "sha256": "a" * 64}],
        **log,
    }
    path = tmp_path / "log.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    before = path.read_bytes()

    with pytest.raises(InvalidReview):
        release_dataset(
            cases,
            name="fake-corpus-cases",
            corpus=CORPUS,
            folder=tmp_path / "private",
            log=path,
            today=TODAY,
        )

    assert not (tmp_path / "private").exists()
    assert path.read_bytes() == before


async def test_the_same_cases_on_a_new_corpus_version_are_released(
    tmp_path: Path,
) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    where = {"folder": tmp_path / "private", "log": tmp_path / "log.json"}
    release_dataset(
        cases, name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )
    newer = CorpusPin(CORPUS.name, "b" * 64)

    second = release_dataset(
        cases, name="fake-corpus-cases", corpus=newer, today=TODAY, **where
    )

    assert second is not None
    assert load_dataset(second.path, releases=where["log"]).metadata.corpus == newer


async def test_an_edited_latest_version_does_not_hide_a_release(
    tmp_path: Path,
) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    where = {"folder": tmp_path / "private", "log": tmp_path / "log.json"}
    first = release_dataset(
        cases[:2], name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )
    assert first is not None
    more = (*cases, replace(cases[0], case_id="extra-case", question="One more?"))
    # Someone pastes the new cases into the released file by hand.
    edited = json.loads(first.path.read_text(encoding="utf-8"))
    elsewhere = release_dataset(
        more,
        name="fake-corpus-cases",
        corpus=CORPUS,
        folder=tmp_path / "other",
        log=tmp_path / "other.json",
        today=TODAY,
    )
    assert elsewhere is not None
    edited["cases"] = json.loads(elsewhere.path.read_text(encoding="utf-8"))["cases"]
    first.path.write_text(json.dumps(edited, ensure_ascii=False), encoding="utf-8")

    second = release_dataset(
        more, name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )

    assert second is not None
    assert second.version == 2


async def test_a_release_without_both_splits_writes_nothing(tmp_path: Path) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    folder, log = tmp_path / "private", tmp_path / "log.json"

    with pytest.raises(InvalidEvaluationDataset, match="every split"):
        release_dataset(
            cases[:1],
            name="fake-corpus-cases",
            corpus=CORPUS,
            folder=folder,
            log=log,
            today=TODAY,
        )

    assert not folder.exists()
    assert not log.exists()


async def test_a_release_log_of_another_dataset_is_refused(tmp_path: Path) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    where = {"folder": tmp_path / "private", "log": tmp_path / "log.json"}
    release_dataset(
        cases, name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )

    with pytest.raises(InvalidReview, match="another dataset"):
        release_dataset(cases, name="other-cases", corpus=CORPUS, today=TODAY, **where)


# Quiet


@settings(max_examples=30, deadline=None)
@given(
    st.sampled_from(["natural", "family", "draft_sha256", "corpus", "reviewer"]),
    st.sampled_from([f"{MARKER}_1", f"{MARKER} Хто погоджує", f"<{MARKER}>"]),
)
def test_no_review_error_repeats_text_from_the_file(field: str, text: str) -> None:
    entry = {
        "run": "r",
        "draft": "d",
        "draft_sha256": "0" * 64,
        "family": "f",
        **{str(check): "todo" for check in Check},
    }
    document: dict[str, object] = {"format": 1, "corpus": "c", "reviewer": "r"}
    if field in entry:
        entry[field] = text
    else:
        document[field] = text
    document["entries"] = [entry]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "review.json"
        path.write_text(json.dumps(document), encoding="utf-8")

        with pytest.raises(InvalidReview) as raised:
            load_review(path)

    assert MARKER not in str(raised.value)
    assert raised.value.__context__ is None


def test_an_entry_is_kept_only_when_every_check_passes() -> None:
    passing = dict.fromkeys(Check, Verdict.PASS)
    entry = Entry("r", "d", "0" * 64, "f", passing)

    assert entry.kept
    for check in Check:
        one_todo = Entry("r", "d", "0" * 64, "f", {**passing, check: Verdict.TODO})
        one_fail = Entry("r", "d", "0" * 64, "f", {**passing, check: Verdict.FAIL})
        assert not one_todo.kept
        assert not one_todo.dropped
        assert not one_fail.kept
        assert one_fail.dropped
