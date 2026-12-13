"""The answer judge: versioned prompt, blinded input, checked replies, the run."""

import asyncio
import dataclasses
import json
import stat
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from knowledge_service.answering.abstention import Decision
from knowledge_service.evaluation_answer_rubrics import (
    RUBRIC,
    AnswerJudgment,
    Level,
    Missing,
    score_answers,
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
    INSTRUCTIONS,
    JUDGE_PROMPT_SHA256,
    JUDGE_PROMPT_VERSION,
    OUTPUT_SCHEMA,
    Finish,
    JudgeAnswer,
    JudgeError,
    JudgeInput,
    JudgeRefused,
    JudgeRefusedRequest,
    JudgeRequest,
    JudgeTimeout,
    JudgeUnavailable,
    RunInProgress,
    RunMismatch,
    build_request,
    check_verdict,
    judge_answers,
    worst_case_cost,
)
from knowledge_service.language import Language
from knowledge_service.pricing import ModelPrice

# Planted in every text and label; only the payload and the run file's raw
# replies may hold the texts, and nothing may hold the labels' marker.
TEXT = "zqxtext"
LABEL = "zqxlabel"
MODEL = "judge-model-2026-01-01"
GOOD: dict[str, object] = {
    "reason": f"Matches both claims {TEXT}.",
    "correctness": "full",
    "claims": [{"number": 1, "covered": False}, {"number": 0, "covered": True}],
    "faithfulness": "partial",
}
UNANSWERABLE_REPLY: dict[str, object] = {
    "reason": "Not in the evidence.",
    "correctness": "none",
    "claims": [],
    "faithfulness": "none",
}


def a_case(case_id: str, *, answerable: bool = True) -> EvaluationCase:
    path = f"{LABEL}/leave.md"
    return EvaluationCase(
        case_id=case_id,
        split=Split.TEST,
        family=f"{LABEL}-family",
        question=f"How many days of leave {TEXT}?",
        question_language=Language.ENGLISH,
        evidence_language=Language.ENGLISH if answerable else None,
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


def _input(
    case_id: str = f"{LABEL}-case", *, answerable: bool = True, answer: str = ""
) -> JudgeInput:
    return JudgeInput(
        case=a_case(case_id, answerable=answerable),
        answer=answer or f"You get 24 days {TEXT}.",
        evidence=(f"Leave is 24 days {TEXT}.", f"Up to 5 days carry over {TEXT}."),
    )


@dataclasses.dataclass(frozen=True)
class Returns:
    """Make the fake judge return `value` as it is, whatever its type."""

    value: object


Reply = dict[str, object] | str | BaseException | JudgeAnswer | Returns | None


class FakeJudge:
    """Answers from a script, one entry per call; the last entry repeats."""

    judge = f"fake/{MODEL}"
    model = MODEL
    price = ModelPrice(
        price_id=MODEL,
        input_usd_per_million_tokens=Decimal(1),
        output_usd_per_million_tokens=Decimal(2),
    )
    max_output_tokens = 1_000

    def __init__(self, *replies: Reply, block: bool = False) -> None:
        self._replies = list(replies) or [GOOD]
        self._block = block
        self.calls: list[JudgeRequest] = []
        self.called = asyncio.Event()

    async def judge_answer(
        self, request: JudgeRequest, *, timeout_seconds: float
    ) -> JudgeAnswer:
        self.calls.append(request)
        self.called.set()
        if self._block:
            await asyncio.Event().wait()
        index = min(len(self.calls), len(self._replies)) - 1
        reply = self._replies[index]
        if isinstance(reply, BaseException):
            raise reply
        if isinstance(reply, JudgeAnswer):
            return reply
        if isinstance(reply, Returns):
            return reply.value  # pyright: ignore[reportReturnType]
        if reply is None:
            return _answer(None, finish=Finish.REFUSED)
        raw = reply if isinstance(reply, str) else json.dumps(reply)
        return _answer(raw)


def _answer(
    raw: str | None, *, finish: Finish = Finish.COMPLETED, model: str = MODEL
) -> JudgeAnswer:
    return JudgeAnswer(
        raw=raw,
        finish=finish,
        served_model=model,
        input_tokens=1_000,
        output_tokens=100,
        latency_ms=7,
    )


# Real cost of one fake reply: 1000 * $1 + 100 * $2 per million tokens.
REPLY_COST = Decimal("0.0012")


def _run(
    judge: FakeJudge,
    inputs: list[JudgeInput],
    path: Path,
    *,
    budget: Decimal = Decimal(1),
    sleeps: list[float] | None = None,
    **options: Any,
) -> Any:
    async def sleep(seconds: float) -> None:
        if sleeps is not None:
            sleeps.append(seconds)

    return asyncio.run(
        judge_answers(
            judge,
            inputs,
            run_file=path,
            budget_usd=budget,
            timeout_seconds=5,
            sleep=sleep,
            **options,
        )
    )


def _file(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def run_file(tmp_path: Path) -> Path:
    return tmp_path / "judgments.json"


# --- the versioned prompt ---------------------------------------------------


def test_the_prompt_is_versioned_and_fingerprinted() -> None:
    assert JUDGE_PROMPT_VERSION == "answer-judge/1"
    assert (
        JUDGE_PROMPT_SHA256
        == "031ff7cdfaad024e9e1334d2336e096b4c2e802d07742422173faa0d9321f128"
    )


def test_the_instructions_hold_every_rubric_word() -> None:
    for levels in RUBRIC.values():
        for words in levels.values():
            assert words in INSTRUCTIONS


def test_the_schema_is_strict_and_asks_for_the_reason_first() -> None:
    assert OUTPUT_SCHEMA["additionalProperties"] is False
    assert next(iter(OUTPUT_SCHEMA["properties"])) == "reason"
    assert set(OUTPUT_SCHEMA["required"]) == set(OUTPUT_SCHEMA["properties"])


# --- the blinded request ----------------------------------------------------


def test_the_judge_reads_only_the_question_answer_claims_and_evidence() -> None:
    request = build_request(_input())
    payload = json.loads(request.payload())

    assert set(payload) == {"question", "answer", "expected_claims", "evidence"}
    assert [claim["number"] for claim in payload["expected_claims"]] == [0, 1]
    assert [item["number"] for item in payload["evidence"]] == [0, 1]
    # No case ID, label, reader, group, path, heading, or reviewer.
    assert LABEL not in request.payload()
    assert "hard" not in request.payload()
    assert TEXT not in repr(request)


def test_the_fingerprint_holds_hashes_not_text() -> None:
    request = build_request(_input())

    assert TEXT not in json.dumps(request.fingerprint())
    assert request.answer_sha256 in json.dumps(request.fingerprint())


@pytest.mark.parametrize(
    "changes",
    [
        {"answer": ""},
        {"answer": "   "},
        {"answer": "x" * 20_001},
        {"answer": "bad\x00text"},
        {"answer": "lone \ud800"},
        {"evidence": ["a list"]},
        {"evidence": ("",)},
        {"evidence": ("x",) * 51},
    ],
)
def test_bad_input_is_refused_before_any_call(
    changes: dict[str, Any], run_file: Path
) -> None:
    item = dataclasses.replace(_input(), **changes)
    judge = FakeJudge()

    with pytest.raises(JudgeRefused) as raised:
        _run(judge, [item], run_file)

    assert judge.calls == []
    assert TEXT not in str(raised.value)


def test_two_inputs_for_one_case_are_refused(run_file: Path) -> None:
    with pytest.raises(JudgeRefused, match="share a case ID"):
        _run(FakeJudge(), [_input(), _input()], run_file)


@pytest.mark.parametrize("budget", [Decimal(-1), Decimal("NaN"), 1.0])
def test_a_bad_budget_is_refused(budget: Any, run_file: Path) -> None:
    with pytest.raises(JudgeRefused, match="budget"):
        _run(FakeJudge(), [_input()], run_file, budget=budget)


@pytest.mark.parametrize(
    "options",
    [{"max_attempts": 0}, {"max_attempts": 6}, {"backoff_seconds": -1.0}],
)
def test_bad_retry_options_are_refused(options: dict[str, Any], run_file: Path) -> None:
    with pytest.raises(JudgeRefused):
        _run(FakeJudge(), [_input()], run_file, **options)


# --- checking the reply -----------------------------------------------------


def test_a_good_reply_becomes_a_judgment_in_claim_order() -> None:
    request = build_request(_input())

    judgment = check_verdict(request, json.dumps(GOOD))

    assert judgment == AnswerJudgment(
        Decision.ANSWER, Level.FULL, (True, False), Level.PARTIAL
    )


def test_an_unanswerable_case_keeps_only_faithfulness() -> None:
    request = build_request(_input(answerable=False))

    judgment = check_verdict(request, json.dumps(UNANSWERABLE_REPLY))

    assert judgment == AnswerJudgment(Decision.ANSWER, faithfulness=Level.NONE)


def _with(**changes: object) -> str:
    return json.dumps({**GOOD, **changes})


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "not json",
        "[]",
        "NaN",
        _with(correctness="excellent"),
        _with(correctness=["full"]),
        _with(faithfulness=2),
        _with(reason=None),
        _with(reason="x" * 4_001),
        _with(claims={"0": True}),
        _with(claims=[{"number": 0, "covered": True}]),
        _with(claims=[{"number": 0, "covered": True}] * 2),
        _with(claims=[{"number": 0, "covered": True}, {"number": 2, "covered": True}]),
        _with(claims=[{"number": 0, "covered": 1}, {"number": 1, "covered": True}]),
        _with(
            claims=[{"number": True, "covered": True}, {"number": 1, "covered": True}]
        ),
        _with(
            claims=[
                {"number": 0, "covered": True, "extra": 1},
                {"number": 1, "covered": True},
            ]
        ),
        json.dumps({**GOOD, "extra": 1}),
        json.dumps({key: value for key, value in GOOD.items() if key != "reason"}),
    ],
)
def test_a_malformed_score_is_no_judgment(raw: str | None) -> None:
    assert check_verdict(build_request(_input()), raw) is None


def test_an_unanswerable_case_refuses_claims() -> None:
    request = build_request(_input(answerable=False))

    assert check_verdict(request, json.dumps(GOOD)) is None


@given(
    st.recursive(
        st.none() | st.booleans() | st.integers() | st.text(),
        lambda c: st.lists(c) | st.dictionaries(st.text(), c),
    )
)
def test_any_json_reply_is_a_judgment_or_none(body: object) -> None:
    request = build_request(_input())
    for raw in (json.dumps(body), json.dumps({**GOOD, "claims": body})):
        result = check_verdict(request, raw)
        assert result is None or type(result) is AnswerJudgment


# --- a run ------------------------------------------------------------------


def test_a_run_judges_every_answer_and_the_scores_accept_it(run_file: Path) -> None:
    inputs = [_input("case-a"), _input("case-b", answerable=False)]
    judge = FakeJudge(GOOD, UNANSWERABLE_REPLY)

    run = _run(judge, inputs, run_file)

    assert run.report.judged == 2
    assert run.report.attempts == 2
    assert run.report.cost_usd == 2 * REPLY_COST
    assert run.report.served_models == (MODEL,)
    assert run.answer_sha256["case-a"] == build_request(inputs[0]).answer_sha256
    abstained = a_case("case-c")
    judgments = {
        **run.judgments,
        "case-c": AnswerJudgment(Decision.ABSTAIN),
    }
    scores = score_answers([item.case for item in inputs] + [abstained], judgments)
    assert scores.slices[0].faithfulness.judged == 2


def test_the_run_file_is_the_restricted_raw_artifact(run_file: Path) -> None:
    run = _run(FakeJudge(), [_input()], run_file)

    assert stat.S_IMODE(run_file.stat().st_mode) == 0o600
    document = _file(run_file)
    assert document["run"]["prompt_sha256"] == JUDGE_PROMPT_SHA256
    assert document["run"]["rubric_version"] == "answer-rubric/1"
    [outcome] = document["outcomes"]
    assert outcome["raw"] == json.dumps(GOOD)
    assert outcome["served_model"] == MODEL
    assert outcome["answer_sha256"] == run.answer_sha256[f"{LABEL}-case"]
    # The report and judgments hold no text.
    assert TEXT not in repr(run)


def test_a_second_run_sends_nothing_and_rebuilds_the_same_judgments(
    run_file: Path,
) -> None:
    first = _run(FakeJudge(), [_input()], run_file)
    again = FakeJudge()

    second = _run(again, [_input()], run_file)

    assert again.calls == []
    assert second.judgments == first.judgments
    assert second.report.skipped == 1
    assert second.report.cost_usd == REPLY_COST


def test_a_refusal_is_final_and_counted(run_file: Path) -> None:
    judge = FakeJudge(None)

    run = _run(judge, [_input()], run_file)
    rerun = FakeJudge()
    _run(rerun, [_input()], run_file)

    assert run.report.rejected == {"refused": 1}
    assert run.judgments[f"{LABEL}-case"].correctness is Missing.JUDGE_FAILED
    assert len(judge.calls) == 1
    assert rerun.calls == []


def test_a_malformed_score_is_rejected_and_never_asked_again(run_file: Path) -> None:
    judge = FakeJudge(_with(correctness="great"), GOOD)

    run = _run(judge, [_input()], run_file)

    assert run.report.rejected == {"malformed": 1}
    assert len(judge.calls) == 1
    judgment = run.judgments[f"{LABEL}-case"]
    assert judgment.completeness is Missing.JUDGE_FAILED


def test_a_cut_off_reply_is_rejected(run_file: Path) -> None:
    judge = FakeJudge(_answer(None, finish=Finish.INCOMPLETE))

    assert _run(judge, [_input()], run_file).report.rejected == {"incomplete": 1}


def test_a_timeout_is_tried_again_with_a_growing_pause(run_file: Path) -> None:
    judge = FakeJudge(JudgeTimeout("slow"), JudgeUnavailable("busy"), GOOD)
    sleeps: list[float] = []
    worst = worst_case_cost(build_request(_input()), judge)

    run = _run(judge, [_input()], run_file, sleeps=sleeps)

    assert sleeps == [2.0, 4.0]
    assert run.report.judged == 1
    assert run.report.retries == 2
    [outcome] = _file(run_file)["outcomes"]
    assert outcome["attempts"] == 3
    # Two failed attempts at their worst case, then the real reply.
    assert Decimal(outcome["cost_usd"]) == 2 * worst + REPLY_COST


def test_a_timeout_on_every_attempt_fails_stops_and_is_sent_again(
    run_file: Path,
) -> None:
    judge = FakeJudge(JudgeTimeout("slow"))
    inputs = [_input("case-a"), _input("case-b")]
    worst = worst_case_cost(build_request(inputs[0]), judge)

    run = _run(judge, inputs, run_file, max_attempts=2)

    assert run.report.failed == "JudgeTimeout"
    assert run.report.pending == 2
    assert [call.case_id for call in judge.calls] == ["case-a", "case-a"]
    assert run.judgments["case-a"].correctness is Missing.JUDGE_FAILED
    assert run.judgments["case-b"].correctness is Missing.NOT_JUDGED
    # The next run sends it again and keeps what the first one spent.
    second = _run(FakeJudge(), inputs, run_file)
    assert second.report.judged == 2
    outcome = _file(run_file)["outcomes"][0]
    assert outcome["attempts"] == 3
    assert Decimal(outcome["cost_usd"]) == 2 * worst + REPLY_COST


@pytest.mark.parametrize("error", [JudgeRefusedRequest("400"), JudgeError("other")])
def test_an_error_that_retrying_cannot_fix_is_not_retried(
    error: JudgeError, run_file: Path
) -> None:
    judge = FakeJudge(error)

    run = _run(judge, [_input()], run_file)

    assert len(judge.calls) == 1
    assert run.report.failed == type(error).__name__


def test_a_reply_from_another_model_is_drift_and_stops_the_run(
    run_file: Path,
) -> None:
    judge = FakeJudge(_answer(json.dumps(GOOD), model="judge-model-latest"))

    run = _run(judge, [_input("case-a"), _input("case-b")], run_file)

    assert run.report.failed == "JudgeModelDrift"
    assert len(judge.calls) == 1
    assert run.judgments["case-a"].correctness is Missing.JUDGE_FAILED
    assert run.report.served_models == ("judge-model-latest",)
    [outcome] = _file(run_file)["outcomes"]
    assert outcome["status"] == "failed"
    assert Decimal(outcome["cost_usd"]) == REPLY_COST


def test_the_budget_stops_before_a_call_that_could_pass_it(run_file: Path) -> None:
    judge = FakeJudge()
    worst = worst_case_cost(build_request(_input("case-a")), judge)

    run = _run(judge, [_input("case-a"), _input("case-b")], run_file, budget=worst)

    assert [call.case_id for call in judge.calls] == ["case-a"]
    assert run.report.stopped_by_budget
    assert run.judgments["case-b"].faithfulness is Missing.NOT_JUDGED


def test_a_zero_budget_sends_nothing(run_file: Path) -> None:
    judge = FakeJudge()

    run = _run(judge, [_input()], run_file, budget=Decimal(0))

    assert judge.calls == []
    assert run.report.stopped_by_budget


def test_a_cancelled_call_leaves_its_worst_case_spent(run_file: Path) -> None:
    judge = FakeJudge(block=True)
    worst = worst_case_cost(build_request(_input()), judge)

    async def cancel_mid_call() -> None:
        task = asyncio.create_task(
            judge_answers(
                judge,
                [_input()],
                run_file=run_file,
                budget_usd=Decimal(1),
                timeout_seconds=5,
            )
        )
        await judge.called.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel_mid_call())

    [outcome] = _file(run_file)["outcomes"]
    assert (outcome["status"], outcome["reason"]) == ("failed", "interrupted")
    assert Decimal(outcome["cost_usd"]) == worst
    # A budget of exactly what was spent leaves no room for another attempt.
    rerun = FakeJudge()
    run = _run(rerun, [_input()], run_file, budget=worst)
    assert rerun.calls == []
    assert run.report.cost_usd == worst


@pytest.mark.parametrize(
    "change",
    [
        lambda: [_input(answer="Another Answer.")],
        lambda: [_input(), _input("case-b")],
    ],
)
def test_a_changed_plan_cannot_reuse_the_run_file(
    change: Callable[[], list[JudgeInput]], run_file: Path
) -> None:
    _run(FakeJudge(), [_input()], run_file)

    with pytest.raises(RunMismatch):
        _run(FakeJudge(), change(), run_file)


def test_another_judge_model_cannot_reuse_the_run_file(run_file: Path) -> None:
    _run(FakeJudge(), [_input()], run_file)
    other = FakeJudge()
    other.judge = "fake/another-model"

    with pytest.raises(RunMismatch):
        _run(other, [_input()], run_file)


def test_a_second_run_of_the_same_file_at_once_is_refused(run_file: Path) -> None:
    import fcntl
    import os

    lock = os.open(run_file.with_name(run_file.name + ".lock"), os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(RunInProgress):
            _run(FakeJudge(), [_input()], run_file)
    finally:
        os.close(lock)


Edit = Callable[[dict[str, Any]], object]
DAMAGE: list[Edit] = [
    lambda doc: doc["outcomes"][0].update(status="judged", raw=None),
    lambda doc: doc["outcomes"][0].update(cost_usd="-1"),
    lambda doc: doc["outcomes"][0].update(attempts=-1),
    lambda doc: doc["outcomes"][0].pop("raw"),
    lambda doc: doc["outcomes"].append(doc["outcomes"][0]),
    lambda doc: doc.update(format=2),
    # Found by the adversarial review: an untyped TypeError.
    lambda doc: doc["outcomes"][0].update(status=[]),
    # Found by the adversarial review: accepted and replayed as judged.
    lambda doc: doc["outcomes"][0].update(answer_sha256="0" * 64),
    lambda doc: doc["outcomes"][0].update(served_model="other-model"),
    lambda doc: doc["outcomes"][0].update(raw="garbage"),
]


@pytest.mark.parametrize("edit", DAMAGE)
def test_a_damaged_run_file_is_refused(edit: Edit, run_file: Path) -> None:
    _run(FakeJudge(), [_input()], run_file)
    document = _file(run_file)
    edit(document)
    run_file.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(JudgeRefused):
        _run(FakeJudge(), [_input()], run_file)


# --- found by the adversarial review ----------------------------------------


def test_a_reply_with_a_lone_surrogate_is_rejected_and_stored(run_file: Path) -> None:
    raw = json.dumps({**GOOD, "reason": "\ud800"}, ensure_ascii=False)
    judge = FakeJudge(raw)

    run = _run(judge, [_input()], run_file)
    rerun = FakeJudge()
    _run(rerun, [_input()], run_file)

    assert run.report.rejected == {"malformed": 1}
    [outcome] = _file(run_file)["outcomes"]
    assert outcome["raw"] is None
    assert rerun.calls == []


def test_a_tiny_cost_is_stored_so_the_next_run_can_read_it(run_file: Path) -> None:
    # One token at $0.75 per million costs 7.5E-7: str() writes an exponent.
    cheap = ModelPrice(
        price_id=MODEL,
        input_usd_per_million_tokens=Decimal("0.75"),
        output_usd_per_million_tokens=Decimal("4.50"),
    )
    tiny = dataclasses.replace(
        _answer(json.dumps(GOOD)), input_tokens=1, output_tokens=0
    )
    first, again = FakeJudge(tiny), FakeJudge()
    first.price = again.price = cheap

    _run(first, [_input()], run_file)
    second = _run(again, [_input()], run_file)

    assert _file(run_file)["outcomes"][0]["cost_usd"] == "0.00000075"
    assert second.report.skipped == 1


@pytest.mark.parametrize(
    "reply",
    [
        Returns(None),
        Returns(dataclasses.replace(_answer(json.dumps(GOOD)), input_tokens=-(10**7))),
        Returns(dataclasses.replace(_answer(json.dumps(GOOD)), input_tokens=10**9)),
        Returns(dataclasses.replace(_answer(None), finish="refused")),
        Returns(dataclasses.replace(_answer(json.dumps(GOOD)), served_model="")),
        Returns(dataclasses.replace(_answer(json.dumps(GOOD)), raw=b"{}")),
    ],
)
def test_an_answer_the_judge_should_not_give_keeps_the_worst_case_and_stops(
    reply: Returns, run_file: Path
) -> None:
    judge = FakeJudge(reply)
    worst = worst_case_cost(build_request(_input("case-a")), judge)

    run = _run(judge, [_input("case-a"), _input("case-b")], run_file)

    assert run.report.failed == "JudgeMalformedResponse"
    assert len(judge.calls) == 1
    assert run.report.cost_usd == worst
    assert run.judgments["case-a"].correctness is Missing.JUDGE_FAILED


@pytest.mark.parametrize(
    "options",
    [
        {"timeout_seconds": 10**400},
        {"backoff_seconds": 10**400},
        {"run_file": "judgments.json"},
    ],
)
def test_huge_numbers_and_a_text_path_are_refused(
    options: dict[str, Any], run_file: Path
) -> None:
    arguments: dict[str, Any] = {
        "run_file": run_file,
        "budget_usd": Decimal(1),
        "timeout_seconds": 5,
        **options,
    }

    with pytest.raises(JudgeRefused):
        asyncio.run(judge_answers(FakeJudge(), [_input()], **arguments))


@pytest.mark.parametrize("question", [42, "lone \ud800"])
def test_a_case_changed_after_loading_is_refused(question: object) -> None:
    item = _input()
    object.__setattr__(item.case, "question", question)

    with pytest.raises(JudgeRefused, match="changed after it was loaded"):
        build_request(item)
