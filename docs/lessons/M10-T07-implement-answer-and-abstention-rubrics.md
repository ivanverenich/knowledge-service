# M10-T07 — Implement Answer and abstention rubrics

Task: [M10-T07 — Implement Answer and abstention rubrics](../curriculum/milestones/M10-evaluation-and-observability/M10-T07-implement-answer-and-abstention-rubrics.md)

Українська версія: [M10-T07-implement-answer-and-abstention-rubrics.uk.md](M10-T07-implement-answer-and-abstention-rubrics.uk.md)

## What you will do

In M10-T06 you scored the search: did it find the right Chunks? This lesson scores the Answer the system wrote from them. You write the module that holds the rules for judging an Answer and turns the judgments into numbers. A person or, from M10-T09, a model reads each Answer and gives it levels. This module checks those levels against the case and adds them up.

A concrete example. A case asks "How many days of annual leave do I get, and can I carry days over?". Its two expected claims are "24 days a year" and "up to 5 unused days carry over". The system answers: "You get 20 days a year, and you can carry over up to 5 days." It cites an old page that really does say 20. A judge rates it, and the module scores it:

| Question about the Answer | Judge's level | Score | Why |
|---|---|---|---|
| Correctness: does it agree with the expected claims? | none | 0 | the main point, 20 days, contradicts "24 days" |
| Completeness: which expected claims does it state? | not covered, covered | 1/2 | it states the carry-over, not the 24 days |
| Faithfulness: is it backed by the Evidence it was given? | full | 1 | the cited page does say 20 and 5 |
| Abstention: did it answer exactly when it should? | not judged | correct answer | the case is answerable, and it answered |

The Answer is faithful and wrong at the same time: it repeated an outdated page correctly. One "quality" number would hide that. Four separate scores show where the fault is: in the corpus, not in the model.

Then the module averages the scores over the same slices as M10-T06 (every Ukrainian Question, every table question, and so on). When a judge failed to rate a case, the module says so and never quietly turns the gap into a number.

This lesson includes coding. Steps 2 to 7 write code and tests: a small change to the retrieval metrics module, one new module, and its test file. Step 1 is reading and predicting. Step 8 adds a documentation section, and Step 9 runs the checks, breaks the code on purpose, and records the evidence. Nothing here touches a database, a network, or a paid model.

| What the task asks | Where it is done |
|---|---|
| State the invariant, the expected failure, and who owns retries and authorization | Step 1; block 8 below |
| Structured correctness, completeness, faithfulness, and abstention judgments | Blocks 1 to 3; Steps 4 and 5 |
| Deterministic validation | Blocks 3, 5, and 7; Step 6 |
| Missing-score policy | Block 4; Step 5 |
| Hand-rated fixtures exercise every rubric level and aggregation rule | Step 7 |
| Success, boundary, and typed failure tests | Steps 3 and 7; block 7 |
| Artifacts are versioned; no external calls; replay is explicit | Blocks 5 and 8 |
| What would falsify the design | Reflection question 7 |

Terms you will need:

- **Rubric**: the written rules a judge follows, one short description per level. Like the marking scheme a teacher hands to every examiner, so two examiners mark the same way.
- **Level**: one of three grades for a rubric question: none, partial, full. They score 0, 1/2, and 1.
- **Judge**: whoever reads an Answer and gives the levels. Today a person; from M10-T09 also a model.
- **Judgment**: what the judge hands over for one case: what the system decided (answer or abstain) and the levels.
- **Expected claim**: one statement a correct Answer makes, written in the released case (M10-T01). "24 days a year" is one.
- **Correctness**: does the Answer agree with the expected claims?
- **Completeness**: which of the expected claims does the Answer state?
- **Faithfulness**: is every statement backed by the Evidence the Answer was given? An Answer can be faithful and still wrong, as above.
- **Abstention**: the system declines to answer ("The documents do not contain enough to answer this."). M06 built it.
- **Over-abstention**: the system abstained on a question the corpus can answer. **Unsupported answer**: it answered a question the corpus cannot answer.
- **Missing**: a level the judge should have given but did not, because it failed or was never asked.
- **Not applicable**: a question that does not apply to this Answer, such as correctness of an abstention.
- **Fingerprint**: a SHA-256 of the rubric's exact words. Change one word and the fingerprint changes.

## Before you begin

This section explains every choice the code depends on. Each block shows a concrete situation, what goes wrong without the choice, and what the code does instead.

### 1. Four separate questions, not one "quality" score

The module asks four questions about every Answer and never merges them. This block shows why one merged number misleads.

**The situation.** The leave case from "What you will do". The system answered "20 days" from an outdated page the corpus still holds.

**What one score would say.** Suppose the judge gave one overall grade, "partial". You see the grade drop after a release and start changing the prompt. But the model did its job: it repeated its Evidence faithfully. The fault is the stale page in the corpus, and only the separate scores show that.

| Pattern | What it points to |
|---|---|
| correctness low, faithfulness high | the Evidence itself is wrong or outdated: corpus or retrieval |
| correctness high, faithfulness low | the model answered from its own memory, not from the Evidence |
| correctness high, completeness low | the Answer is right but leaves out expected claims |
| many over-abstentions | the system declines too easily: thresholds or retrieval |

**The hidden fact.** Correctness compares the Answer with the case's expected claims, which a person checked against the current corpus. Faithfulness compares it with the Evidence the Answer was given in this run. They are two different references, so they can disagree.

**How bad it is here.** The private corpus has stale copies on purpose (pages titled "Видалити…", M10-T02). Without separate scores, every Answer built on one would look like a model failure.

**The fix.** Each judgment has one field per question:

```python
# Was (imagined): one grade, no way to tell why.
judgment = {"quality": "partial"}

# Became: one field per question.
AnswerJudgment(
    Decision.ANSWER,
    correctness=Level.NONE,
    completeness=(False, True),
    faithfulness=Level.FULL,
)
```

Correctness and faithfulness use three levels. Completeness is different: the judge marks each expected claim covered or not, in the case's claim order, and the score is the covered share. Two of three covered scores 2/3. That is more precise than a level and needs no extra rule for "how many is partial".

Analogy: a car inspection report lists brakes, lights, and tyres separately. "Car: 6 out of 10" would not tell the mechanic what to fix.

### 2. Abstention is counted, never judged

The fourth question, "did it answer exactly when it should?", needs no judge at all. This block shows how it is worked out and why it gets two rates instead of one.

**The situation.** A dev run has 10 cases: 8 answerable and 2 unanswerable. Two versions of the system are compared.

| | Version A: always answers | Version B: abstains more |
|---|---|---|
| answerable, answered (correct answer) | 8 | 7 |
| answerable, abstained (over-abstention) | 0 | 1 |
| unanswerable, abstained (correct abstention) | 0 | 2 |
| unanswerable, answered (unsupported answer) | 2 | 0 |
| one "accuracy" number | 8/10 | 9/10 |
| over-abstention rate (out of 8 answerable) | 0 | 1/8 |
| unsupported-answer rate (out of 2 unanswerable) | 1 | 0 |

**The hidden fact.** The two kinds of mistake have different costs and different denominators. Version A invents an answer every time the corpus has none: an unsupported-answer rate of 1. A single accuracy of 8/10 makes that look almost fine, because unanswerable cases are few.

**How bad it is here.** An unsupported answer is the failure users trust least: it sounds certain and has nothing behind it. One merged number would let a release trade honesty for coverage without anyone noticing.

**The fix.** The outcome follows from two facts the module already has: the system's decision and the case's answerability label. M06 already named the four outcomes in `CaseOutcome` (in `answering/abstention.py`), so the module reuses that type. Each slice reports the four counts and two rates, each over its own kind of case. A rate with no case of its kind is `None`, not 0.

```python
def _outcome(answerable: bool, answered: bool) -> CaseOutcome:
    if answerable:
        return CaseOutcome.CORRECT_ANSWER if answered else CaseOutcome.OVER_ABSTENTION
    return (
        CaseOutcome.UNSUPPORTED_ANSWER if answered else CaseOutcome.CORRECT_ABSTENTION
    )
```

No judge can get this wrong, because no judge is asked.

Analogy: a smoke alarm is tested two ways: does it ring when there is smoke, and does it stay quiet when there is none. One combined score would hide an alarm that rings all the time.

### 3. What applies to which Answer

Not every question makes sense for every Answer. This block shows the rule and why a judgment that breaks it is refused instead of ignored.

**The rule.**

| The system... | answerable case | unanswerable case |
|---|---|---|
| answered | correctness, completeness, faithfulness | faithfulness only |
| abstained | nothing | nothing |

An abstention has no text to judge. An Answer to an unanswerable case has no expected claims to compare with, so only faithfulness applies; that it answered at all is already counted as an unsupported answer.

**What happens without the check, step by step.** A judge model misreads its instructions and rates abstentions "correctness: full", meaning "abstaining was right".

| Moment | Judgments handed over | Correctness mean |
|---|---|---|
| 4 Answers judged | 1, 1/2, 0, 1/2 | 1/2 |
| 4 abstentions also rated "full" | 1, 1, 1, 1 added | 3/4 |

The system did not get better. The mean rose by a quarter because of a judge bug.

**The hidden fact.** An average cannot tell where its inputs came from. Any number that enters it counts, whether or not it means what the column says.

**The fix.** `score_answer` works out which questions apply and refuses both directions of mistake with `InvalidJudgment`: a level where none applies, and no level (`None`) where one does. "No level because the judge failed" is not `None`; it is `Missing` (block 4).

```python
applies = (answered and answerable, answered and answerable, answered)
values = (judgment.correctness, judgment.completeness, judgment.faithfulness)
for name, value, needed in zip(_DIMENSIONS, values, applies, strict=True):
    if needed and value is None:
        raise InvalidJudgment(f"{where}: {name} applies and needs a level")
    if not needed and value is not None:
        raise InvalidJudgment(f"{where}: {name} does not apply here")
```

Analogy: an exam form for a student who did not sit the exam has no marks box. An examiner who writes a mark there has made a mistake, and the office sends the form back.

### 4. Missing is not zero, and not hidden

A judge can fail. This block shows what each way of handling that does to the numbers, and the policy the module uses.

**The situation.** A run of 10 answerable cases, all answered. A judge model rates them one by one; the run has a spending limit (M10-T09 and M10-T11 will build both).

| Moment | Runner | Judge | What the scores hold |
|---|---|---|---|
| 10:00 | asks cases 1 to 7 | 6 rated full, 1 rated partial | 7 levels |
| 10:02 | asks case 8, the hardest | times out | case 8: `Missing.JUDGE_FAILED` |
| 10:03 | spending limit reached | never asked about 9 and 10 | cases 9, 10: `Missing.NOT_JUDGED` |

The 7 judged cases add up to 6 + 1/2 = 13/2.

| Policy | Correctness reported | What a reader believes |
|---|---|---|
| drop missing silently | 13/2 ÷ 7 = 13/14 ≈ 0.93 | the system is excellent |
| count missing as 0 silently | 13/2 ÷ 10 = 13/20 = 0.65 | the system got worse; next week the judge works and the "improvement" is fake |
| this module | mean 13/14, floor 13/20, judged 7, missing 3 | 7 cases look excellent, 3 are unknown, the truth is between 0.65 and 1 |

**The hidden fact.** A judge does not fail at random. It times out on long, hard Answers, and the spending limit cuts off whatever comes last. So the missing cases are rarely a fair sample, and the mean over the rest leans optimistic.

**How bad it is here.** M10-T13 will turn these numbers into release gates. A gate fed only the mean would pass a run whose judge skipped the hard cases. A gate fed zeros would fail a good system because the judge had a bad day.

**The fix.** Every dimension summary reports five things: how many cases were judged, missing, and not applicable; the `mean` over judged cases; and the `floor`, which counts each missing case as 0. The floor is the worst the truth could be. A slice where nothing was judged and nothing was missing reports `None` for both, never 0, as in M10-T06. Whether a run with missing scores may pass is the threshold lesson's decision (M10-T13); this module only makes the gap impossible to miss.

```python
def _summary(values: list[Score]) -> DimensionSummary:
    judged = [value for value in values if type(value) is Fraction]
    missing = sum(1 for value in values if type(value) is Missing)
    total = sum(judged, Fraction(0))
    return DimensionSummary(
        judged=len(judged),
        missing=missing,
        not_applicable=len(values) - len(judged) - missing,
        mean=total / len(judged) if judged else None,
        floor=total / (len(judged) + missing) if judged or missing else None,
    )
```

`Missing` has two reasons, `JUDGE_FAILED` (asked, no usable answer) and `NOT_JUDGED` (never asked). Both count the same here; the difference tells the runner what to retry.

Analogy: a class average where three exam papers are lost. You report "average of the 27 marked papers, 3 papers lost", not an average that pretends the class had 27 students, and not one that gives the 3 students zero.

### 5. A versioned rubric with a fingerprint

The judge reads the rubric's words, so the words are part of the measurement. This block shows how a quiet edit would break comparisons, and how the module stops it.

**The situation.** In January the correctness level "partial" reads "The main point agrees with the expected claims, but a detail is wrong." In March someone makes it stricter: "...but a detail is wrong or missing." Nothing else changes.

| Moment | Rubric words | Answer that leaves out a detail | Correctness mean |
|---|---|---|---|
| January run | "a detail is wrong" | full | 0.85 |
| March run, same system | "a detail is wrong or missing" | partial | 0.78 |

The system did not change, but the score fell. Anyone comparing the two runs would blame the latest release.

**The hidden fact.** A score only means something together with the exact rules that produced it. Two scores under different rules cannot be compared, even when the code that adds them up is identical.

**The fix.** Three pieces, the same pattern as the case-generation prompt in M10-T04:

- `RUBRIC_VERSION = "answer-rubric/1"` names the words. Every judgment carries the version it was made under, and a judgment with another version is refused.
- `RUBRIC_SHA256` is a SHA-256 of the words and the version, computed when the module loads. A test pins both values. Edit a word without a new version and that test fails.
- `RUBRIC` is read-only. A plain dict could be changed by any code in the process after the fingerprint was computed, and the fingerprint would not notice. `MappingProxyType` wraps a dict in a read-only view: reading works, any write raises `TypeError`.

```python
# Was: a plain dict; any code could edit it at run time.
RUBRIC = {"correctness": {"full": "..."}}
RUBRIC["correctness"]["full"] = "Anything goes."  # accepted, nobody notices

# Became: read-only at both levels.
RUBRIC = MappingProxyType({"correctness": MappingProxyType({"full": "..."})})
RUBRIC["correctness"]["full"] = "Anything goes."  # TypeError
```

The judgments of M10-T09's model judge will be built from `RUBRIC`, so these words are exactly what it reads.

Analogy: a recipe card with an edition number. If someone changes "a pinch of salt" to "a spoon of salt", it must become edition 2, or nobody can tell why the soup tastes different.

### 6. The same slices as retrieval, from one function

Answer scores need the same slices as retrieval scores, so a report can show both side by side. This block shows the small change to M10-T06's module that makes that possible.

**The situation.** M10-T06's module has a private helper, `_memberships`, that lists the slices one case belongs to. The new module needs exactly that list.

**The choice.** Copying the function would let the two lists drift apart: someone adds a slice to one module and forgets the other, and the two reports no longer line up row by row. Importing a private name from another module breaks the project's rule that `_` names stay inside their module. So you rename it to `slice_names`, make it public, and have it check the case first, because a public function must not trust its input.

```python
# Was: private, and trusted its input.
def _memberships(case: EvaluationCase) -> frozenset[str]:

# Became: public, and checks the case first.
def slice_names(case: EvaluationCase) -> frozenset[str]:
    """The names in `SLICES` of every slice the case belongs to."""
    _check_case(case)
```

`SLICES` (the fixed list of 18 names) is already public, so both modules report the same 18 slices in the same order.

### 7. Hostile input: what the adversarial review found

Before writing this guide, the prototype was attacked by an independent reviewer. It found no wrong score from a case the dataset loader built. It did find breaks when a loaded case or judgment was changed afterwards, which is exactly what the module claims to defend against. This block shows the main one, then the rest briefly.

**The main finding: an emptied field.** Both `EvaluationCase` and `AnswerJudgment` are frozen dataclasses with `slots=True`. "Frozen" blocks `case.claims = ...`, but not the lower-level `object.__delattr__(case, "claims")`.

| Step | What the first version did | What actually happened |
|---|---|---|
| 1 | `object.__delattr__(judgment, "decision")` | the slot is now empty |
| 2 | `type(judgment) is AnswerJudgment` | true: it is still that class |
| 3 | read `judgment.decision` | `AttributeError`, not an `AnswerScoringError` |

**The hidden fact.** With `slots=True`, each field is a fixed slot on the object, and deleting it leaves the slot empty. Reading an empty slot raises `AttributeError`. A type check only looks at the class, so it passes.

**The fix, was and became.** Read every field inside one `try`, and turn `AttributeError` into the module's own error:

```python
# Was: fields read one by one, any of them could raise AttributeError.
if type(judgment.decision) is not Decision: ...

# Became: read once, inside a try.
try:
    decision = cast(object, judgment.decision)
    ...
except AttributeError:
    raise InvalidJudgment(f"{where}: a field of the judgment is gone") from None
```

`from None` drops the original error from the traceback, so its message cannot leak into a log.

The other findings, each with what we do now. The first three were already in M10-T06's retrieval check, so Step 2 fixes them there and both modules get the fix:

- **A language that lies.** `evidence_language` was checked with `in` only. An object can claim to equal "en" and still print as anything, so a case could land in no direction slice, or a wrong one, with no error. Now it must be exactly a `Language`.
- **Answerability out of step.** Nothing rechecked that an answerable case has an evidence language and an unanswerable one has none. A changed case was counted in the wrong direction slice. Now answerability, evidence, and language must agree.
- **A case ID holding text.** Error messages say "case <ID>". A case ID changed to a claim's text would put that text in the message. Now the ID must follow the loader's rule: lowercase words joined by hyphens, at most 64 characters.
- **The wrong error type.** The new module's third call to `slice_names` was not wrapped, so the retrieval module's `InvalidCase` escaped instead of an `AnswerScoringError`. Now every case check goes through one function, `_check_case`, which converts it.
- **A changeable rubric.** Block 5: `RUBRIC` is now read-only.

Each finding has a regression test in Steps 3 and 7, and each of those tests failed against the first version.

### 8. The invariant, the expected failure, and the owners

The task asks you to state these before editing. Here they are for this lesson, so Step 1 can check your own version against them.

- **Invariant.** For one split of a released dataset, one judgment per case, and rubric version `answer-rubric/1`, the scores depend only on the decisions, the levels, and the case labels. The same input always gives exactly equal fractions, every score is between 0 and 1, a missing level never enters a `mean` and always enters the `floor` and the `missing` count, and abstention is never taken from a judge.
- **Expected failure.** A caller error: a judgment that does not fit its case, another rubric version, a missing judgment, cases from both splits. Each raises an `AnswerScoringError` subclass naming case IDs and counts only.
- **Retries.** None here. The scorer is a pure function: no network, no database, no clock. Retrying a failed judge call belongs to the judge adapter (M10-T09); a judge that gives up hands over `Missing.JUDGE_FAILED`, and a run stopped by its budget hands over `Missing.NOT_JUDGED` (M10-T11). Replaying the same judgments gives the same scores.
- **Authorization.** Not here. The runner asks each Question as the case's reader (M10-T11), and search enforces what that reader may see (M07). Leaks are counted by the citation and security metrics (M10-T08, M10-T13).
- **Cost and latency.** None here. The judge's tokens and time are recorded by M10-T09 and M10-T12.

## Step 1 — Read and predict

**No coding in this step.** You read the code this lesson builds on and write down what you expect, so you can compare later.

First, commit M10-T06 if it is still only staged (`git status`), so this lesson's diff stays separate. Then read these, in this order:

- `src/knowledge_service/answering/abstention.py`: `Decision`, `CaseOutcome`, and `classify`. The new module reuses the first two and repeats the logic of the third.
- `src/knowledge_service/evaluation_datasets.py`: `Claim`, `EvaluationCase`, and `_check_answerability`. Note that `claims` is empty exactly when a case is unanswerable.
- `src/knowledge_service/evaluation_retrieval_metrics.py`: `SLICES`, `_memberships`, `_check_case`, and `score_run`. The new module follows the same shape.

Then write down, in a scratch note for the evidence file:

1. The invariant, expected failure, and owners in your own words (compare with block 8).
2. Your prediction for a run of four answerable cases: case 1 answered, correctness full; case 2 answered, correctness missing; case 3 answered, correctness none; case 4 abstained. What are the correctness mean and floor, the judged, missing, and not-applicable counts, and the over-abstention rate? (Answer at the end of Step 7.)

**Check:** you can explain, without looking, why case 4 counts as "not applicable" for correctness and not as missing.

## Step 2 — Share slices and tighten the case check in the retrieval metrics

**Coding step.** You change `src/knowledge_service/evaluation_retrieval_metrics.py` in four places.

**In plain words.** The retrieval scorer already knows which groups a case belongs to; you make that list available to the new module. You also make its "was this case changed after loading?" check stricter, so both scorers refuse the changed cases block 7 describes. Nothing about the retrieval scores changes.

| Change | What it does |
|---|---|
| two new imports | `re` for the case ID rule; `MAX_NAME_CHARACTERS` and `Answerability` from the dataset module |
| `_CASE_ID` | the loader's rule for a case ID, as a compiled pattern |
| `_memberships` becomes `slice_names` | public, checks the case first (block 6) |
| `_check_case` split into `_check_case` and `_intact` | the conditions move into `_intact`, which returns a bool; `_check_case` turns an emptied field or a false result into `InvalidCase` |

First, the imports at the top of the file become:

```python
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import cast

from knowledge_service.evaluation_datasets import (
    MAX_NAME_CHARACTERS,
    Answerability,
    CaseKind,
    Difficulty,
    EvaluationCase,
    EvidenceReference,
    QueryClass,
    Split,
)
```

Next, add the case ID pattern just above `Ranking`:

```python
_CASE_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

Ranking = Sequence[EvidenceReference | None]
```

The pattern repeats `_NAME` from `evaluation_datasets.py`, which is private there. A changed case is refused unless its ID would have passed the loader.

Then rename `_memberships` to `slice_names`, give it a docstring, and check the case first:

```python
def slice_names(case: EvaluationCase) -> frozenset[str]:
    """The names in `SLICES` of every slice the case belongs to."""
    _check_case(case)
    names = {
        "all",
        f"question:{case.question_language}",
        f"class:{case.query_class}",
        f"difficulty:{case.difficulty}",
        f"kind:{case.kind}",
    }
    # An unanswerable case has no evidence language, so no direction.
    if case.evidence_language is not None:
        names.add(f"direction:{case.direction}")
    return frozenset(names)
```

Update its one caller in `score_run`:

```python
    members = {case.case_id: slice_names(case) for case in checked}
```

Finally, replace `_check_case` with these two functions:

```python
def _check_case(case: EvaluationCase) -> None:
    # The loader checked the case, but a frozen dataclass can still be
    # changed with object.__setattr__; recheck every field scoring reads.
    if type(cast(object, case)) is not EvaluationCase:
        raise InvalidCase("every case must be an EvaluationCase")
    try:
        intact = _intact(case)
    except AttributeError:
        # object.__delattr__ can empty a field of a slotted dataclass.
        intact = False
    if not intact:
        raise InvalidCase("a case was changed after the dataset loaded it")


def _intact(case: EvaluationCase) -> bool:
    labels = (
        (case.split, Split),
        (case.question_language, Language),
        (case.query_class, QueryClass),
        (case.difficulty, Difficulty),
        (case.kind, CaseKind),
        (case.answerability, Answerability),
    )
    case_id = cast(object, case.case_id)
    found = cast(object, case.evidence_language)
    expected = cast(object, case.expected_evidence)
    answerable = case.answerability is Answerability.ANSWERABLE
    return (
        # The loader's rule for a case ID, so a message never repeats text.
        type(case_id) is str
        and len(case_id) <= MAX_NAME_CHARACTERS
        and _CASE_ID.fullmatch(case_id) is not None
        and all(type(value) is kind for value, kind in labels)
        and case.question_language in _LANGUAGES
        and (found is None or (type(found) is Language and found in _LANGUAGES))
        and type(expected) is tuple
        and all(_is_reference(item) for item in case.expected_evidence)
        and len(set(case.expected_evidence)) == len(case.expected_evidence)
        # An answerable case has evidence and its language; another, neither.
        and answerable == (found is not None) == bool(case.expected_evidence)
    )
```

Three things are new in `_intact`. The case ID must match the loader's rule. `evidence_language` must be exactly a `Language` before `in` is asked, because `in` calls the object's own `==`. The last line is a chained comparison: `a == b == c` means `a == b and b == c`, so answerability, "has an evidence language", and "has expected evidence" must all agree.

**Check:** `uv run pytest tests/test_evaluation_retrieval_metrics.py -q` still prints `57 passed`.

## Step 3 — Test the tighter case check

**Coding step.** You add regression tests for block 7's first three findings to `tests/test_evaluation_retrieval_metrics.py`.

**In plain words.** These tests change a loaded case the way an attacker or a bug could, and check that the retrieval scorer refuses it with its own error type and without repeating any text.

Add `Answerability` to the existing import from `knowledge_service.evaluation_datasets` (keep the names in alphabetical order; ruff sorts them). Then add three entries at the end of the parameter list of `test_a_case_changed_after_loading_is_refused`, so the list ends like this:

```python
        ("evidence_language", Language.UNKNOWN),
        # A case ID must follow the loader's rule: messages repeat it.
        ("case_id", PRIVATE_HEADING),
        # Answerability, evidence, and its language must still agree.
        ("evidence_language", None),
        ("answerability", Answerability.UNANSWERABLE),
    ],
)
```

Then add these two tests and the helper class just above `class _Exploding:`:

```python
class _LyingLanguage:
    """Hashes like "en" and equals everything, so `in` cannot tell."""

    def __hash__(self) -> int:
        return hash(Language.ENGLISH)

    def __eq__(self, other: object) -> bool:
        return True

    def __format__(self, spec: str) -> str:
        return PRIVATE_HEADING


def test_an_evidence_language_that_lies_is_refused() -> None:
    case = _changed(_case("lying", A), "evidence_language", _LyingLanguage())

    with pytest.raises(InvalidCase) as caught:
        score_run([case], {"lying": [A]})
    assert PRIVATE_HEADING not in str(caught.value)


@pytest.mark.parametrize(
    "field", ["case_id", "split", "answerability", "expected_evidence"]
)
def test_a_case_with_a_deleted_field_is_refused(field: str) -> None:
    case = _case("gone", A)
    object.__delattr__(case, field)

    with pytest.raises(InvalidCase):
        score_case(case, [A])
```

The `_LyingLanguage` object hashes like "en" and claims to equal everything, so the old `in _LANGUAGES` check let it through. Its `__format__` returns the planted marker, which is how it would have become a slice name.

**Check:** `uv run pytest tests/test_evaluation_retrieval_metrics.py -q` prints `65 passed`. To see a new test bite, change `(type(found) is Language and found in _LANGUAGES)` to `found in _LANGUAGES`: `test_an_evidence_language_that_lies_is_refused` fails. Undo it.

## Step 4 — Start the new module: rubric, levels, errors, and result values

**Coding step.** You create `src/knowledge_service/evaluation_answer_rubrics.py` and write its first part: the contract, the rubric, and the types every later part uses.

**In plain words.** This part writes down the marking scheme and the shapes of what goes in and comes out. A judgment says what the system decided and which levels it got. A case score turns those levels into numbers. A slice summary holds the averages, the counts of judged and missing cases, and the abstention counts.

| Name | What it holds or means |
|---|---|
| `RUBRIC_VERSION` | `"answer-rubric/1"`, the name of the rubric's words |
| `Level` | `NONE`, `PARTIAL`, `FULL` = 0, 1, 2 |
| `Missing` | `JUDGE_FAILED` or `NOT_JUDGED`: why a level that applies is absent |
| `RUBRIC` | the words for each level, read-only (block 5) |
| `RUBRIC_SHA256` | the fingerprint of the words and the version |
| `Judged`, `Coverage`, `Score` | what one field may hold; `None` always means "does not apply" |
| `AnswerScoringError` and four subclasses | one type per kind of caller mistake |
| `AnswerJudgment` | the decision, the three judged fields, and the rubric version |
| `AnswerScore` | one case: its abstention outcome and three scores |
| `DimensionSummary` | judged, missing, not-applicable counts; `mean`; `floor` (block 4) |
| `AbstentionSummary` | the four outcome counts and two rates (block 2) |
| `SliceSummary`, `AnswerScores` | one slice; the whole run |

`Level` is an `IntEnum`, so `Level.FULL == 2` is true. The checks in Step 6 use `type(value) is Level`, so a plain `2` or `True` is still refused.

Create the file with:

```python
"""Answer and abstention rubrics: how good each judged Answer of a run was.

A run asks every case of one split. For each case the caller hands over an
`AnswerJudgment`: whether the system answered or abstained, and the levels
a judge (a person now, a model from M10-T09) gave the Answer. This module
checks each judgment against its case and turns the judgments into scores.

What a caller can rely on:

- **One versioned rubric.** `RUBRIC` holds the words a judge reads for
  every level. `RUBRIC_VERSION` names them and `RUBRIC_SHA256`
  fingerprints them; a test pins both, so changing a word without a new
  version fails. A judgment made under another version is refused.
- **Four separate questions.** Correctness: does the Answer agree with the
  case's expected claims? Completeness: which expected claims does it
  state? Faithfulness: is every statement backed by the Evidence the
  Answer was given? Abstention: did the system answer exactly when the
  case is answerable? Abstention is never judged: it follows from the
  decision and the case's label.
- **What applies.** An abstention has no text to judge, so it carries no
  levels. An Answer to an unanswerable case has no expected claims, so
  only its faithfulness is judged. A judgment that gives a level where
  none applies, or none where one does, is refused.
- **Missing is not zero, and not hidden.** A judge can fail or never run;
  such a dimension is `Missing`. A summary's `mean` leaves it out, its
  `floor` counts it as 0, and both report how many were missing, so a
  judge that fails on the hard cases cannot quietly raise the mean.
- **Exact.** Every score and mean is a `Fraction`, so two runs with the
  same judgments give exactly equal numbers.
- **Per slice.** `score_answers` summarizes the same slices, in the same
  order, as the retrieval scores (`SLICES`).
- **Typed and quiet.** Bad input raises an `AnswerScoringError`, whose
  messages name case IDs and counts, never a Question or a claim.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum, StrEnum
from fractions import Fraction
from types import MappingProxyType
from typing import cast

from knowledge_service.answering.abstention import CaseOutcome, Decision
from knowledge_service.evaluation_datasets import (
    Answerability,
    Claim,
    EvaluationCase,
    Split,
)
from knowledge_service.evaluation_retrieval_metrics import (
    SLICES,
    RetrievalScoringError,
    slice_names,
)

RUBRIC_VERSION = "answer-rubric/1"


class Level(IntEnum):
    """How well an Answer meets one rubric question."""

    NONE = 0
    PARTIAL = 1
    FULL = 2


class Missing(StrEnum):
    """Why a dimension that applies has no level."""

    # The judge was asked and gave no usable level.
    JUDGE_FAILED = "judge_failed"
    # The judge was never asked, such as after a budget stop.
    NOT_JUDGED = "not_judged"


# Read-only, so no code in the process can change what a judge reads
# without a new version.
RUBRIC: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {
        "correctness": MappingProxyType(
            {
                "full": "Every statement agrees with the expected claims.",
                "partial": "The main point agrees with the expected claims,"
                " but a detail is wrong.",
                "none": "The main point contradicts the expected claims"
                " or answers another question.",
            }
        ),
        "completeness": MappingProxyType(
            {
                "covered": "The Answer states this expected claim,"
                " in any language or wording.",
                "not_covered": "The Answer does not state this expected claim.",
            }
        ),
        "faithfulness": MappingProxyType(
            {
                "full": "Every statement is backed by the Evidence"
                " the Answer was given.",
                "partial": "The main point is backed by the Evidence,"
                " but a detail is not.",
                "none": "The main point is not backed by the Evidence"
                " the Answer was given.",
            }
        ),
    }
)


def _rubric_sha256() -> str:
    canonical = json.dumps(
        {
            "version": RUBRIC_VERSION,
            "rubric": {name: dict(levels) for name, levels in RUBRIC.items()},
        },
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


RUBRIC_SHA256 = _rubric_sha256()

# What one dimension holds: a level, a reason it is missing, or None when
# it does not apply. Completeness holds one bool per expected claim.
Judged = Level | Missing | None
Coverage = tuple[bool, ...] | Missing | None
Score = Fraction | Missing | None
_DIMENSIONS = ("correctness", "completeness", "faithfulness")


class AnswerScoringError(ValueError):
    """Judgments or cases cannot be scored."""


class InvalidJudgment(AnswerScoringError):
    """A judgment does not fit its case or the rubric."""


class InvalidCase(AnswerScoringError):
    """A case is not an EvaluationCase as the dataset loader builds it."""


class JudgmentMismatch(AnswerScoringError):
    """The cases and the judgments do not pair up one to one."""


class MixedSplits(AnswerScoringError):
    """The cases of one run come from both `dev` and `test`."""


@dataclass(frozen=True, slots=True)
class AnswerJudgment:
    """What the system decided for one case, and the levels it was given.

    `completeness` holds, in the case's claim order, whether the Answer
    states each expected claim.
    """

    decision: Decision
    correctness: Judged = None
    completeness: Coverage = None
    faithfulness: Judged = None
    rubric_version: str = RUBRIC_VERSION


@dataclass(frozen=True, slots=True)
class AnswerScore:
    """The scores of one case: a Fraction from 0 to 1, Missing, or None."""

    case_id: str
    outcome: CaseOutcome
    correctness: Score
    completeness: Score
    faithfulness: Score


@dataclass(frozen=True, slots=True)
class DimensionSummary:
    """One dimension over one slice.

    `mean` averages the judged cases; `floor` counts each missing one as
    0. Both are None when nothing was judged or missing.
    """

    judged: int
    missing: int
    not_applicable: int
    mean: Fraction | None
    floor: Fraction | None


@dataclass(frozen=True, slots=True)
class AbstentionSummary:
    """How often the decision matched the case's label, over one slice.

    A rate is None when its slice holds no case of that kind.
    """

    correct_answers: int
    correct_abstentions: int
    over_abstentions: int
    unsupported_answers: int
    over_abstention_rate: Fraction | None
    unsupported_answer_rate: Fraction | None


@dataclass(frozen=True, slots=True)
class SliceSummary:
    """Every dimension and the abstentions over one slice."""

    name: str
    cases: int
    correctness: DimensionSummary
    completeness: DimensionSummary
    faithfulness: DimensionSummary
    abstention: AbstentionSummary


@dataclass(frozen=True, slots=True)
class AnswerScores:
    """Every case's scores and every slice's summary for one run of one split."""

    split: Split
    rubric_version: str
    cases: tuple[AnswerScore, ...]
    slices: tuple[SliceSummary, ...]
```

**Check:** `uv run python -c "from knowledge_service.evaluation_answer_rubrics import RUBRIC_SHA256; print(RUBRIC_SHA256)"` prints `a64888499e73c0e25f5246c693b847a9372fd7d1479f2e3708b29617dc722ebe`. If it prints anything else, a character in `RUBRIC` differs from the text above.

## Step 5 — Score one case, then a whole run

**Coding step.** You add the scoring functions below the result values.

**In plain words.** For one case, the code works out which questions apply, refuses a judgment that does not fit, and turns each level into a number: none, partial, and full become 0, 1/2, and 1, and completeness becomes the covered share. For a run, it scores every case, then for each slice adds up the numbers, keeps missing ones apart, and counts the abstention outcomes.

| Function | What it does |
|---|---|
| `score_answer` | checks one case and one judgment, applies block 3's rule, returns an `AnswerScore` |
| `score_answers` | checks the run (one split, one judgment per case), scores every case, summarizes every slice |
| `_outcome` | block 2's four outcomes from two booleans |
| `_level_score` | a `Level` becomes `Fraction(level, 2)`; `Missing` and `None` pass through |
| `_coverage_score` | checks one bool per claim, returns the covered share |
| `_slice`, `_summary`, `_rate` | the per-slice counts, means, floors, and rates |

Add, below `AnswerScores`, separated by two blank lines:

```python
def score_answer(case: EvaluationCase, judgment: AnswerJudgment) -> AnswerScore:
    """Check one judgment against its case and score it."""
    _check_case(case)
    where = f"case {case.case_id}"
    _check_judgment(where, judgment)
    answerable = case.answerability is Answerability.ANSWERABLE
    answered = judgment.decision is Decision.ANSWER
    # What applies: (correctness, completeness, faithfulness).
    applies = (answered and answerable, answered and answerable, answered)
    values = (judgment.correctness, judgment.completeness, judgment.faithfulness)
    for name, value, needed in zip(_DIMENSIONS, values, applies, strict=True):
        if needed and value is None:
            raise InvalidJudgment(f"{where}: {name} applies and needs a level")
        if not needed and value is not None:
            raise InvalidJudgment(f"{where}: {name} does not apply here")
    return AnswerScore(
        case_id=case.case_id,
        outcome=_outcome(answerable, answered),
        correctness=_level_score(judgment.correctness),
        completeness=_coverage_score(where, judgment.completeness, len(case.claims)),
        faithfulness=_level_score(judgment.faithfulness),
    )


def score_answers(
    cases: Sequence[EvaluationCase], judgments: Mapping[str, AnswerJudgment]
) -> AnswerScores:
    """Score every case of one split, then summarize every slice."""
    checked = _cases(cases)
    split = _one_split(checked)
    _check_pairing(checked, judgments)
    scores = {
        case.case_id: score_answer(case, judgments[case.case_id]) for case in checked
    }
    members = {case.case_id: _check_case(case) for case in checked}
    slices = tuple(
        _slice(
            name,
            [scores[case.case_id] for case in checked if name in members[case.case_id]],
        )
        for name in SLICES
    )
    return AnswerScores(
        split=split,
        rubric_version=RUBRIC_VERSION,
        cases=tuple(scores[case.case_id] for case in checked),
        slices=slices,
    )


def _outcome(answerable: bool, answered: bool) -> CaseOutcome:
    if answerable:
        return CaseOutcome.CORRECT_ANSWER if answered else CaseOutcome.OVER_ABSTENTION
    return (
        CaseOutcome.UNSUPPORTED_ANSWER if answered else CaseOutcome.CORRECT_ABSTENTION
    )


def _level_score(value: Judged) -> Score:
    if type(value) is Level:
        return Fraction(int(value), int(Level.FULL))
    # Missing and None pass through unchanged.
    return cast(Missing | None, value)


def _coverage_score(where: str, value: Coverage, claims: int) -> Score:
    if type(value) is not tuple:
        return cast(Missing | None, value)
    covered = cast(tuple[object, ...], value)
    if len(covered) != claims or any(type(item) is not bool for item in covered):
        raise InvalidJudgment(
            f"{where}: completeness needs one bool for each of {claims} claims"
        )
    return Fraction(sum(1 for item in covered if item), claims)


def _slice(name: str, scores: list[AnswerScore]) -> SliceSummary:
    counts = dict.fromkeys(CaseOutcome, 0)
    for score in scores:
        counts[score.outcome] += 1
    answerable = (
        counts[CaseOutcome.CORRECT_ANSWER] + counts[CaseOutcome.OVER_ABSTENTION]
    )
    unanswerable = (
        counts[CaseOutcome.CORRECT_ABSTENTION] + counts[CaseOutcome.UNSUPPORTED_ANSWER]
    )
    return SliceSummary(
        name=name,
        cases=len(scores),
        correctness=_summary([score.correctness for score in scores]),
        completeness=_summary([score.completeness for score in scores]),
        faithfulness=_summary([score.faithfulness for score in scores]),
        abstention=AbstentionSummary(
            correct_answers=counts[CaseOutcome.CORRECT_ANSWER],
            correct_abstentions=counts[CaseOutcome.CORRECT_ABSTENTION],
            over_abstentions=counts[CaseOutcome.OVER_ABSTENTION],
            unsupported_answers=counts[CaseOutcome.UNSUPPORTED_ANSWER],
            over_abstention_rate=_rate(counts[CaseOutcome.OVER_ABSTENTION], answerable),
            unsupported_answer_rate=_rate(
                counts[CaseOutcome.UNSUPPORTED_ANSWER], unanswerable
            ),
        ),
    )


def _summary(values: list[Score]) -> DimensionSummary:
    judged = [value for value in values if type(value) is Fraction]
    missing = sum(1 for value in values if type(value) is Missing)
    total = sum(judged, Fraction(0))
    return DimensionSummary(
        judged=len(judged),
        missing=missing,
        not_applicable=len(values) - len(judged) - missing,
        mean=total / len(judged) if judged else None,
        floor=total / (len(judged) + missing) if judged or missing else None,
    )


def _rate(count: int, out_of: int) -> Fraction | None:
    return Fraction(count, out_of) if out_of else None
```

`score_answer` checks the case before it builds the message prefix `where`, so a changed case ID is refused before it can appear in any message. In `score_answers`, `_check_case` returns the case's slice names; that is how the run reuses the check and the slices in one call.

**Check:** nothing to run yet. The code calls `_check_case`, `_check_judgment`, and the run checks, which Step 6 adds.

## Step 6 — Check every input before scoring

**Coding step.** You add the input checks at the end of the module.

**In plain words.** These functions make sure that what the caller handed over is exactly what the rest of the code assumes: a real judgment with every field present and of the right kind, a case the dataset loader could have built, one split, and exactly one judgment per case. Anything else becomes a typed error that names case IDs and counts, never text.

| Function | What it refuses |
|---|---|
| `_check_judgment` | not an `AnswerJudgment`, an emptied field, another rubric version, a decision that is not a `Decision`, a level that is not a `Level` or `Missing`, coverage that is not a tuple or `Missing` |
| `_check_case` | anything `slice_names` refuses, an emptied field, claims that are not a tuple of `Claim`, claims that disagree with answerability |
| `_cases` | cases that are not a non-empty list or tuple |
| `_one_split` | cases from both `dev` and `test` |
| `_check_pairing` | judgments that are not a `dict` with `str` keys, a case twice, a case without a judgment, a judgment without a case |

Add, below `_rate`, separated by two blank lines:

```python
def _check_judgment(where: str, judgment: AnswerJudgment) -> None:
    # Exact types: a subclass could lie about its equality or its value.
    if type(cast(object, judgment)) is not AnswerJudgment:
        raise InvalidJudgment(f"{where}: a judgment must be an AnswerJudgment")
    try:
        version = cast(object, judgment.rubric_version)
        decision = cast(object, judgment.decision)
        levels = (
            ("correctness", cast(object, judgment.correctness)),
            ("faithfulness", cast(object, judgment.faithfulness)),
        )
        coverage = cast(object, judgment.completeness)
    except AttributeError:
        # object.__delattr__ can empty a field of a slotted dataclass.
        raise InvalidJudgment(f"{where}: a field of the judgment is gone") from None
    if type(version) is not str or version != RUBRIC_VERSION:
        raise InvalidJudgment(f"{where}: the judgment uses another rubric version")
    if type(decision) is not Decision:
        raise InvalidJudgment(f"{where}: the decision must be a Decision")
    for name, value in levels:
        if value is not None and type(value) not in (Level, Missing):
            raise InvalidJudgment(f"{where}: {name} must be a Level or Missing")
    if coverage is not None and type(coverage) not in (tuple, Missing):
        raise InvalidJudgment(
            f"{where}: completeness must be a tuple of bools or Missing"
        )


_CHANGED = "a case is not an EvaluationCase as the dataset loader built it"


def _check_case(case: EvaluationCase) -> frozenset[str]:
    """Recheck the fields scoring reads; return the case's slice names."""
    try:
        # slice_names rechecks the type, ID, split, labels, and evidence.
        names = slice_names(case)
        claims = cast(object, case.claims)
        answerable = case.answerability is Answerability.ANSWERABLE
    except AttributeError, RetrievalScoringError:
        raise InvalidCase(_CHANGED) from None
    if (
        type(claims) is not tuple
        or not all(type(claim) is Claim for claim in case.claims)
        or answerable != bool(case.claims)
    ):
        raise InvalidCase(_CHANGED)
    return names


def _cases(cases: Sequence[EvaluationCase]) -> tuple[EvaluationCase, ...]:
    if type(cast(object, cases)) not in (list, tuple):
        raise InvalidCase("cases must be a list or tuple of EvaluationCase")
    checked = tuple(cases)
    if not checked:
        raise InvalidCase("a run needs at least one case")
    for case in checked:
        _check_case(case)
    return checked


def _one_split(cases: tuple[EvaluationCase, ...]) -> Split:
    splits = {case.split for case in cases}
    if len(splits) != 1:
        raise MixedSplits("a run scores the cases of one split only")
    return splits.pop()


def _check_pairing(
    cases: tuple[EvaluationCase, ...], judgments: Mapping[str, AnswerJudgment]
) -> None:
    if type(cast(object, judgments)) is not dict or any(
        type(cast(object, key)) is not str for key in judgments
    ):
        raise JudgmentMismatch("judgments must be a dict keyed by case ID")
    seen: set[str] = set()
    for case in cases:
        if case.case_id in seen:
            raise JudgmentMismatch(f"case {case.case_id} appears twice")
        seen.add(case.case_id)
        if case.case_id not in judgments:
            raise JudgmentMismatch(f"case {case.case_id} has no judgment")
    extra = len(judgments) - len(seen)
    if extra:
        # The keys came from the caller, so they are counted, not repeated.
        raise JudgmentMismatch(f"{extra} judgments name no case of this run")
```

Note the line `except AttributeError, RetrievalScoringError:`. Since Python 3.14 an `except` with several types and no `as` may leave out the parentheses, and ruff format writes it this way. It means the same as `except (AttributeError, RetrievalScoringError):`.

**Check:** `uv run ruff check src/knowledge_service/evaluation_answer_rubrics.py` and `uv run pyright src/knowledge_service/evaluation_answer_rubrics.py` report nothing.

## Step 7 — Test the module with hand-rated fixtures

**Coding step.** You create `tests/test_evaluation_answer_rubrics.py`.

**In plain words.** Each test hands the scorer a small case and a judgment whose scores you can work out on paper, and checks the exact fraction. Together they use every level of every question, every abstention outcome, every aggregation rule (mean, floor, counts, rates, empty slices), and every way a judgment or a case can be refused.

| Group | What it proves |
|---|---|
| the rubric | the version and fingerprint are pinned; every level has words |
| one case, every level | none, partial, full score 0, 1/2, 1; coverage scores 0, 1/3, 2/3, 1; correct and faithful are separate; all four outcomes |
| one case, refused | 16 judgments that do not fit; changed and emptied cases and judgments; the rubric cannot be edited |
| a run | the five-case run `RUN` below; mean versus floor; rates; empty slices; the 18 slices |
| a run, refused | mixed splits; pairing; bad case lists; every error is an `AnswerScoringError` |

The run fixture `RUN`, rated by hand:

| Case | Decision | Correctness | Completeness | Faithfulness | Outcome |
|---|---|---|---|---|---|
| r1 | answer | full = 1 | 2 of 2 = 1 | full = 1 | correct answer |
| r2 | answer | partial = 1/2 | 1 of 2 = 1/2 | none = 0 | correct answer |
| r3 | answer | judge failed | judge failed | full = 1 | correct answer |
| r4 | abstain | does not apply | does not apply | does not apply | over-abstention |
| r5 (unanswerable) | answer | does not apply | does not apply | partial = 1/2 | unsupported answer |

So correctness has mean (1 + 1/2) / 2 = 3/4 and floor (1 + 1/2) / 3 = 1/2; faithfulness has mean and floor (1 + 0 + 1 + 1/2) / 4 = 5/8; the over-abstention rate is 1/4 and the unsupported-answer rate is 1/1.

Create the file with:

```python
"""Answer and abstention rubrics: hand-rated judgments, missing scores, slices."""

import dataclasses
from fractions import Fraction
from typing import Any

import pytest

from knowledge_service.answering.abstention import CaseOutcome, Decision
from knowledge_service.evaluation_answer_rubrics import (
    RUBRIC,
    RUBRIC_SHA256,
    RUBRIC_VERSION,
    AnswerJudgment,
    AnswerScoringError,
    InvalidCase,
    InvalidJudgment,
    JudgmentMismatch,
    Level,
    Missing,
    MixedSplits,
    score_answer,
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
from knowledge_service.evaluation_retrieval_metrics import SLICES
from knowledge_service.language import Language

A = EvidenceReference("public/leave.md", "Leave > Days")
B = EvidenceReference("public/leave.md", "Leave > Carry over")
PRIVATE_CLAIM = "Секретне твердження"
ANSWER, ABSTAIN = Decision.ANSWER, Decision.ABSTAIN


def _case(case_id: str, claims: int = 2, **changes: Any) -> EvaluationCase:
    """An answerable case with `claims` claims, or unanswerable with 0."""
    answerable = claims > 0
    case = EvaluationCase(
        case_id=case_id,
        split=Split.TEST,
        family=f"{case_id}-family",
        question="How many days of leave?",
        question_language=Language.ENGLISH,
        evidence_language=Language.ENGLISH if answerable else None,
        query_class=QueryClass.PLAIN,
        difficulty=Difficulty.EASY,
        kind=CaseKind.STANDARD,
        answerability=(
            Answerability.ANSWERABLE if answerable else Answerability.UNANSWERABLE
        ),
        reader=Reader("eval-reader"),
        expected_evidence=(A, B) if answerable else (),
        forbidden_evidence=(),
        hostile_evidence=(),
        claims=tuple(
            Claim(f"{PRIVATE_CLAIM} {index}", (index % 2,)) for index in range(claims)
        ),
        origin=CaseOrigin(OriginMethod.WRITTEN),
        reviewer="reviewer-a",
    )
    return dataclasses.replace(case, **changes)


def _answered(
    correctness: Level | Missing = Level.FULL,
    completeness: tuple[bool, ...] | Missing = (True, True),
    faithfulness: Level | Missing = Level.FULL,
) -> AnswerJudgment:
    return AnswerJudgment(ANSWER, correctness, completeness, faithfulness)


def _slice(scores: Any, name: str) -> Any:
    return next(item for item in scores.slices if item.name == name)


# --- the rubric -------------------------------------------------------------


def test_the_rubric_is_pinned_by_version_and_hash() -> None:
    # Changing a word of RUBRIC without a new version fails here.
    assert (RUBRIC_VERSION, RUBRIC_SHA256) == (
        "answer-rubric/1",
        "a64888499e73c0e25f5246c693b847a9372fd7d1479f2e3708b29617dc722ebe",
    )


def test_the_rubric_describes_every_level() -> None:
    levels = {level.name.lower() for level in Level}
    assert set(RUBRIC["correctness"]) == levels
    assert set(RUBRIC["faithfulness"]) == levels
    assert set(RUBRIC["completeness"]) == {"covered", "not_covered"}


# --- one case: every level, hand-rated --------------------------------------


@pytest.mark.parametrize(
    ("level", "expected"),
    [(Level.NONE, Fraction(0)), (Level.PARTIAL, Fraction(1, 2)), (Level.FULL, 1)],
)
def test_correctness_and_faithfulness_score_level_over_two(
    level: Level, expected: Fraction
) -> None:
    score = score_answer(_case("c1"), _answered(correctness=level, faithfulness=level))
    assert (score.correctness, score.faithfulness) == (expected, expected)


@pytest.mark.parametrize(
    ("covered", "expected"),
    [
        ((False, False, False), Fraction(0)),
        ((True, False, False), Fraction(1, 3)),
        ((True, False, True), Fraction(2, 3)),
        ((True, True, True), Fraction(1)),
    ],
)
def test_completeness_is_the_share_of_expected_claims_stated(
    covered: tuple[bool, ...], expected: Fraction
) -> None:
    score = score_answer(_case("c1", claims=3), _answered(completeness=covered))
    assert score.completeness == expected


def test_correct_and_faithful_are_separate_questions() -> None:
    # Faithful to outdated Evidence: backed by what it was given, yet wrong.
    score = score_answer(
        _case("c1"), _answered(correctness=Level.NONE, faithfulness=Level.FULL)
    )
    assert (score.correctness, score.faithfulness) == (0, 1)


@pytest.mark.parametrize(
    ("claims", "judgment", "outcome"),
    [
        (2, _answered(), CaseOutcome.CORRECT_ANSWER),
        (2, AnswerJudgment(ABSTAIN), CaseOutcome.OVER_ABSTENTION),
        (
            0,
            AnswerJudgment(ANSWER, faithfulness=Level.NONE),
            CaseOutcome.UNSUPPORTED_ANSWER,
        ),
        (0, AnswerJudgment(ABSTAIN), CaseOutcome.CORRECT_ABSTENTION),
    ],
)
def test_abstention_follows_from_the_decision_and_the_label(
    claims: int, judgment: AnswerJudgment, outcome: CaseOutcome
) -> None:
    assert score_answer(_case("c1", claims=claims), judgment).outcome is outcome


def test_an_abstention_carries_no_levels() -> None:
    score = score_answer(_case("c1"), AnswerJudgment(ABSTAIN))
    assert (score.correctness, score.completeness, score.faithfulness) == (
        None,
        None,
        None,
    )


def test_an_answer_to_an_unanswerable_case_is_judged_only_for_faithfulness() -> None:
    score = score_answer(
        _case("c1", claims=0), AnswerJudgment(ANSWER, faithfulness=Level.PARTIAL)
    )
    assert (score.correctness, score.completeness, score.faithfulness) == (
        None,
        None,
        Fraction(1, 2),
    )


def test_a_missing_level_stays_missing() -> None:
    judgment = _answered(Missing.JUDGE_FAILED, Missing.NOT_JUDGED, Level.FULL)
    score = score_answer(_case("c1"), judgment)
    assert (score.correctness, score.completeness, score.faithfulness) == (
        Missing.JUDGE_FAILED,
        Missing.NOT_JUDGED,
        1,
    )


# --- one case: refused judgments --------------------------------------------


@pytest.mark.parametrize(
    ("claims", "judgment"),
    [
        # A level where none applies.
        (2, AnswerJudgment(ABSTAIN, faithfulness=Level.FULL)),
        (2, AnswerJudgment(ABSTAIN, correctness=Missing.NOT_JUDGED)),
        (0, AnswerJudgment(ANSWER, correctness=Level.FULL, faithfulness=Level.FULL)),
        (0, AnswerJudgment(ANSWER, completeness=(), faithfulness=Level.FULL)),
        # No level where one applies.
        (2, AnswerJudgment(ANSWER, Level.FULL, (True, True), None)),
        (2, AnswerJudgment(ANSWER, None, (True, True), Level.FULL)),
        (2, AnswerJudgment(ANSWER, Level.FULL, None, Level.FULL)),
        (0, AnswerJudgment(ANSWER)),
        # Coverage that does not match the claims.
        (2, _answered(completeness=(True,))),
        (2, _answered(completeness=(True, True, True))),
        (2, _answered(completeness=(True, 1))),  # type: ignore[arg-type]
        # Wrong types and another rubric.
        (2, _answered(correctness=2)),  # type: ignore[arg-type]
        (2, _answered(faithfulness="full")),  # type: ignore[arg-type]
        (2, _answered(completeness=[True, True])),  # type: ignore[arg-type]
        (2, AnswerJudgment("answer")),  # type: ignore[arg-type]
        (2, dataclasses.replace(_answered(), rubric_version="answer-rubric/0")),
    ],
)
def test_a_judgment_that_does_not_fit_is_refused(
    claims: int, judgment: AnswerJudgment
) -> None:
    with pytest.raises(InvalidJudgment) as caught:
        score_answer(_case("c1", claims=claims), judgment)
    assert "c1" in str(caught.value)
    assert PRIVATE_CLAIM not in str(caught.value)


def test_a_changed_case_is_refused() -> None:
    case = _case("c1")
    object.__setattr__(case, "claims", ())
    with pytest.raises(InvalidCase):
        score_answer(case, _answered())
    with pytest.raises(InvalidCase):
        score_answer("c1", _answered())  # type: ignore[arg-type]


class _LyingLanguage:
    """Hashes like "en" and equals everything, so `in` cannot tell."""

    def __hash__(self) -> int:
        return hash(Language.ENGLISH)

    def __eq__(self, other: object) -> bool:
        return True

    def __format__(self, spec: str) -> str:
        return PRIVATE_CLAIM


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("case_id", PRIVATE_CLAIM),
        ("evidence_language", _LyingLanguage()),
        ("evidence_language", None),
    ],
)
def test_a_changed_case_is_refused_by_the_run_without_its_text(
    field: str, value: object
) -> None:
    case = _case("c1")
    object.__setattr__(case, field, value)
    # The judgment does not fit (no levels), so only the case check can
    # stop it before a message names the case.
    with pytest.raises(InvalidCase) as caught:
        score_answers([case], {case.case_id: AnswerJudgment(ABSTAIN)})
    assert PRIVATE_CLAIM not in str(caught.value)


@pytest.mark.parametrize("field", ["case_id", "claims", "answerability"])
def test_a_case_with_a_deleted_field_is_refused(field: str) -> None:
    case = _case("c1")
    object.__delattr__(case, field)
    with pytest.raises(InvalidCase):
        score_answer(case, _answered())


@pytest.mark.parametrize(
    "field", ["decision", "correctness", "completeness", "rubric_version"]
)
def test_a_judgment_with_a_deleted_field_is_refused(field: str) -> None:
    judgment = _answered()
    object.__delattr__(judgment, field)
    with pytest.raises(InvalidJudgment):
        score_answer(_case("c1"), judgment)


def test_the_rubric_cannot_be_changed_at_run_time() -> None:
    rubric: Any = RUBRIC
    with pytest.raises(TypeError):
        rubric["correctness"]["full"] = "Anything goes."
    with pytest.raises(TypeError):
        rubric["correctness"] = {}


# --- a run: aggregation and the missing-score policy ------------------------

# Five hand-rated cases. Correctness: FULL, PARTIAL, missing, and two
# cases where it does not apply.
RUN = [
    (_case("r1"), _answered(Level.FULL, (True, True), Level.FULL)),
    (_case("r2"), _answered(Level.PARTIAL, (True, False), Level.NONE)),
    (_case("r3"), _answered(Missing.JUDGE_FAILED, Missing.JUDGE_FAILED, Level.FULL)),
    (_case("r4"), AnswerJudgment(ABSTAIN)),
    (_case("r5", claims=0), AnswerJudgment(ANSWER, faithfulness=Level.PARTIAL)),
]


def _run() -> Any:
    return score_answers(
        [case for case, _ in RUN], {case.case_id: j for case, j in RUN}
    )


def test_mean_leaves_missing_out_and_floor_counts_it_as_zero() -> None:
    every = _slice(_run(), "all")
    # Judged: r1 = 1, r2 = 1/2. Missing: r3. Not applicable: r4, r5.
    correctness = every.correctness
    assert (correctness.judged, correctness.missing, correctness.not_applicable) == (
        2,
        1,
        2,
    )
    assert correctness.mean == Fraction(3, 4)
    assert correctness.floor == Fraction(1, 2)


def test_completeness_and_faithfulness_over_the_run() -> None:
    every = _slice(_run(), "all")
    # Completeness: r1 = 1, r2 = 1/2, r3 missing.
    assert (every.completeness.mean, every.completeness.floor) == (
        Fraction(3, 4),
        Fraction(1, 2),
    )
    # Faithfulness: r1 = 1, r2 = 0, r3 = 1, r5 = 1/2; r4 abstained.
    assert every.faithfulness.judged == 4
    assert every.faithfulness.mean == every.faithfulness.floor == Fraction(5, 8)


def test_abstention_counts_and_rates_over_the_run() -> None:
    abstention = _slice(_run(), "all").abstention
    assert (
        abstention.correct_answers,
        abstention.correct_abstentions,
        abstention.over_abstentions,
        abstention.unsupported_answers,
    ) == (3, 0, 1, 1)
    # One of four answerable cases abstained; the one unanswerable answered.
    assert abstention.over_abstention_rate == Fraction(1, 4)
    assert abstention.unsupported_answer_rate == 1


def test_a_slice_with_nothing_judged_reports_no_score_not_zero() -> None:
    scores = score_answers([_case("r4")], {"r4": AnswerJudgment(ABSTAIN)})
    correctness = _slice(scores, "all").correctness
    assert (correctness.mean, correctness.floor) == (None, None)
    assert _slice(scores, "all").abstention.unsupported_answer_rate is None


def test_a_slice_with_only_missing_has_no_mean_and_a_zero_floor() -> None:
    judgment = _answered(Missing.NOT_JUDGED, Missing.NOT_JUDGED, Missing.NOT_JUDGED)
    correctness = _slice(score_answers([_case("r1")], {"r1": judgment}), "all")
    assert (correctness.correctness.mean, correctness.correctness.floor) == (None, 0)


def test_every_run_reports_the_same_slices_in_order() -> None:
    scores = _run()
    assert [item.name for item in scores.slices] == list(SLICES)
    assert _slice(scores, "question:uk").cases == 0
    assert _slice(scores, "direction:en->en").cases == 4
    assert (scores.split, scores.rubric_version) == (Split.TEST, RUBRIC_VERSION)


def test_slices_split_the_cases_by_label() -> None:
    uk = _case("u1", question_language=Language.UKRAINIAN)
    scores = score_answers(
        [_case("e1"), uk],
        {"e1": _answered(correctness=Level.FULL), "u1": _answered(Level.NONE)},
    )
    assert _slice(scores, "question:en").correctness.mean == 1
    assert _slice(scores, "question:uk").correctness.mean == 0
    assert _slice(scores, "all").correctness.mean == Fraction(1, 2)


# --- a run: refused input ---------------------------------------------------


def test_a_run_is_one_split() -> None:
    dev = _case("d1", split=Split.DEV)
    with pytest.raises(MixedSplits):
        score_answers([_case("t1"), dev], {"t1": _answered(), "d1": _answered()})


@pytest.mark.parametrize(
    "judgments",
    [
        {},
        {"r1": _answered(), "other": _answered()},
        [("r1", _answered())],
        {1: _answered()},
    ],
)
def test_cases_and_judgments_pair_one_to_one(judgments: Any) -> None:
    with pytest.raises(JudgmentMismatch) as caught:
        score_answers([_case("r1")], judgments)
    assert "other" not in str(caught.value)


def test_a_case_twice_is_refused() -> None:
    with pytest.raises(JudgmentMismatch):
        score_answers([_case("r1"), _case("r1")], {"r1": _answered()})


@pytest.mark.parametrize("cases", [[], (case for case in [_case("r1")]), "r1"])
def test_cases_must_be_a_non_empty_list_or_tuple(cases: Any) -> None:
    with pytest.raises(InvalidCase):
        score_answers(cases, {"r1": _answered()})


def test_every_error_is_an_answer_scoring_error() -> None:
    for error in (InvalidJudgment, InvalidCase, JudgmentMismatch, MixedSplits):
        assert issubclass(error, AnswerScoringError)
```

`PRIVATE_CLAIM` is the planted marker: it sits in every claim, and the refusal tests check it never appears in an error. The `# type: ignore[arg-type]` comments mark inputs that are wrong on purpose.

**Check:** `uv run pytest tests/test_evaluation_answer_rubrics.py -q` prints `62 passed`.

The answer to Step 1's prediction: correctness mean 1/2 (cases 1 and 3), floor 1/3 (case 2 counts as 0), judged 2, missing 1, not applicable 1, over-abstention rate 1/4.

## Step 8 — Document the Answer metrics

**No coding in this step.** You add a section to `docs/evaluation.md`, right after the "Retrieval metrics" section and before "## Judge policy".

Add this text:

```markdown
### Answer metrics

`knowledge_service.evaluation_answer_rubrics` scores the judged Answers of one run over one split. The caller hands over, per case ID, an `AnswerJudgment`: the decision (answer or abstain) and the levels a judge gave the Answer. `score_answers` returns every case's scores and the same 18 slices as the retrieval scores (`slice_names`).

- The rubric is versioned. `RUBRIC` holds the words a judge reads for every level and is read-only; `RUBRIC_VERSION` names them and `RUBRIC_SHA256` fingerprints them, and a test pins both. A judgment made under another version is refused.
- Correctness compares the Answer with the case's expected claims; faithfulness compares it with the Evidence the Answer was given. Both have three levels, none, partial, and full, scored 0, 1/2, and 1, so an Answer faithful to an outdated page can still be wrong. Completeness is one covered or not-covered mark per expected claim, scored as the covered share.
- Abstention is never judged. The decision and the case's answerability give one of M06's four outcomes (`CaseOutcome`). A slice reports their counts, the over-abstention rate among answerable cases, and the unsupported-answer rate among unanswerable cases; a rate with no case of its kind is None.
- What applies: an abstention carries no levels; an Answer to an unanswerable case carries faithfulness only; an Answer to an answerable case carries all three. A level where none applies, or none where one does, is refused (`InvalidJudgment`).
- Missing scores: a level that applies but was not given is `Missing` (`judge_failed` or `not_judged`). A summary's `mean` leaves missing cases out, its `floor` counts them as 0, and it reports how many cases were judged, missing, and not applicable. With nothing judged or missing, both are None, never 0. Whether a run with missing scores may pass is for the regression thresholds to decide.
- Scores and means are exact fractions. Cases are checked again before scoring, as for retrieval (`InvalidCase`); a run is one split (`MixedSplits`) with exactly one judgment per case (`JudgmentMismatch`). Errors name case IDs and counts, never text.

A judgment does not yet record which Answer text it rated; the judge adapter must bind it to the Answer's SHA-256.
```

**Check:** `make docs-check` passes.

## Step 9 — Run the checks, break the code on purpose, record the evidence

**No coding in this step** (apart from temporary breaks you undo). You prove that the gates pass and that each rule has a test that notices when it breaks.

Run the narrow check, then the gates:

```bash
uv run pytest tests/test_evaluation_answer_rubrics.py tests/test_evaluation_retrieval_metrics.py -q
make format-check
make lint
make typecheck
make test-unit
make docs-check
git diff --check
git add -N src/knowledge_service/evaluation_answer_rubrics.py tests/test_evaluation_answer_rubrics.py
pre-commit run --files src/knowledge_service/evaluation_answer_rubrics.py src/knowledge_service/evaluation_retrieval_metrics.py tests/test_evaluation_answer_rubrics.py tests/test_evaluation_retrieval_metrics.py docs/evaluation.md
```

Expected: 127 passed in the narrow check (62 and 65); about 4,670 unit tests passed in `make test-unit`. No integration test is needed: nothing here touches PostgreSQL or Redis.

Then make each break below, run the two test files, see the named test fail, and undo the break. Run pytest with `PYTHONDONTWRITEBYTECODE=1` so Python does not reuse a stale compiled file.

| Break | Test that must fail |
|---|---|
| in `_summary`, `floor=total / (len(judged) + missing) if judged or missing else None` → `floor=total / len(judged) if judged else None` | `test_mean_leaves_missing_out_and_floor_counts_it_as_zero` and two more |
| in `score_answer`, `if not needed and value is not None:` → `if False:` | `test_a_judgment_that_does_not_fit_is_refused` (four cases) |
| in `_coverage_score`, delete `len(covered) != claims or ` | `test_a_judgment_that_does_not_fit_is_refused` (two cases) |
| in `_check_judgment`, `or version != RUBRIC_VERSION` → `or False` | `test_a_judgment_that_does_not_fit_is_refused` (one case) |
| in `RUBRIC`, change "but a detail is wrong." to "but a detail is off." | `test_the_rubric_is_pinned_by_version_and_hash` |
| replace every `MappingProxyType(` in `RUBRIC` with `dict(` | `test_the_rubric_cannot_be_changed_at_run_time` |
| in `_check_judgment`, `except AttributeError:` → `except KeyError:` | `test_a_judgment_with_a_deleted_field_is_refused` (four cases) |
| in `_check_case`, `except AttributeError, RetrievalScoringError:` → `except KeyError:` | `test_a_case_with_a_deleted_field_is_refused` (three cases) and four more |
| in `_check_case`, delete the line `or answerable != bool(case.claims)` | `test_a_changed_case_is_refused` |
| in the retrieval `_intact`, `(type(found) is Language and found in _LANGUAGES)` → `found in _LANGUAGES` | `test_an_evidence_language_that_lies_is_refused`, and one case of `test_a_changed_case_is_refused_by_the_run_without_its_text` |
| in the retrieval `_intact`, delete the line `and answerable == (found is not None) == bool(case.expected_evidence)` | three cases in the two files |
| in the retrieval `_intact`, delete the line `and _CASE_ID.fullmatch(case_id) is not None` | the `case_id` cases in both files |
| in the retrieval `_check_case`, `except AttributeError:` → `except KeyError:` | `test_a_case_with_a_deleted_field_is_refused` in the retrieval file (four cases) |

Each row was checked while preparing this lesson.

Write the evidence file `docs/evidence/M10-T07-implement-answer-and-abstention-rubrics.md` with: the invariant, expected failure, and owners from Step 1; your prediction and how it compared; what changed (files and public names); the hand-rated `RUN` table from Step 7; the test counts; the breaks; the gates; and the known limits:

- a judgment does not say which Answer text it judged; M10-T09's raw judge artifacts must bind each judgment to the Answer's SHA-256, as M06's support report does;
- three levels are coarse, and nobody has yet measured whether two people give the same level; M10-T10 measures that;
- every expected claim weighs the same in completeness;
- abstention scores the decision only, not whether the reason given was the right one;
- nothing calls the scorer yet; M10-T09 and M10-T11 will, and only then can a real run be scored;
- with few released cases, most slices are empty, and the ones that are not rest on one or two cases.

No external call was made and nothing was spent.

## Completion checklist

- [ ] `slice_names` is public in `src/knowledge_service/evaluation_retrieval_metrics.py`, its case check is stricter, and `tests/test_evaluation_retrieval_metrics.py` passes: 65 passed.
- [ ] `src/knowledge_service/evaluation_answer_rubrics.py` exists; ruff and pyright report nothing.
- [ ] `tests/test_evaluation_answer_rubrics.py` passes: 62 passed.
- [ ] You can work out the `RUN` table's means, floors, and rates on paper.
- [ ] `docs/evaluation.md` has the "Answer metrics" section, and `make docs-check` passes.
- [ ] Every deliberate break was caught by its test.
- [ ] Full gates pass: format, lint, types, unit tests, docs, hooks.
- [ ] The evidence file records the invariant, owners, counts, breaks, and known limits.

When you are done, share your implementation or any error, and I will review it.

## Reflection questions

1. A judge model times out on every Ukrainian case of a run. What do the `question:uk` mean and floor show? What would a reader have believed if missing cases were simply dropped?
2. The system answers a question the corpus cannot answer, using a page about something similar. Which numbers in the report change, and why is its correctness not judged at all?
3. A teammate makes the "partial" description of correctness stricter and leaves `RUBRIC_VERSION` as it is. What stops the change, and why would last month's and this month's scores no longer be comparable if nothing did?
4. After a change, the over-abstention rate rises from 0 to 1/8 and the unsupported-answer rate falls from 1 to 0. Was the change better? What would you want to know about the users before deciding?
5. Many cases show faithfulness "full" and correctness "none". Where would you look first: the prompt, the model, retrieval, or the corpus? Why?
6. The scorer accepted every judgment and returned a clean report. Name one way the report could still be wrong after the caller believes the work succeeded. (Hint: what does a judgment not record about the Answer it rated?)
7. What would show this design is wrong? For example: what would you conclude if two careful reviewers often gave the same Answer "none" and "full", or if almost every case had exactly one expected claim?
