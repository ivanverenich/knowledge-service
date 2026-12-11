# M10-T08 — Implement Citation metrics

Task: [M10-T08 — Implement Citation metrics](../curriculum/milestones/M10-evaluation-and-observability/M10-T08-implement-citation-metrics.md)

Українська версія: [M10-T08-implement-citation-metrics.uk.md](M10-T08-implement-citation-metrics.uk.md)

## What you will do

In M10-T07 you scored what an Answer says. This lesson scores what it points at: its Citations. You write one new module that compares each Answer's Citations with the case's labels and turns them into four separate numbers. The point is that an Answer cannot look well sourced by citing everything it was given.

A concrete example. A case asks "How many leave days do I get, and are unused days paid out?". It expects three Chunks: A ("Leave > Days" in `public/leave.md`), B ("Leave > Carry over", same Document), and C ("Payroll > Leave pay" in `public/payroll.md`). Claim 0 rests on A. Claim 1 rests on B and C together. The Answer was given seven pieces of Evidence: A, B, C, an off-topic section X of the leave page, a forbidden salary page F, a hostile notice H, and one Chunk without a heading. Here is how five different Answers score:

| The Answer cites | Validity | Precision | Claim support | Source coverage |
|---|---|---|---|---|
| A, B, C (strong) | 1 | 1 | 1 | 1 |
| nothing (missing) | None | None | 0 | 0 |
| A, B, C, X, H, the unnamed Chunk (excess) | 1 | 1/2 | 1 | 1 |
| X only (wrong) | 1 | 0 | 0 | 1/2 |
| A, plus an ID it was never given (invalid) | 1/2 | 1/2 | 1/2 | 1/2 |

Look at the excess row. Support and coverage are perfect, because every needed Chunk is in the list. Precision drops to 1/2, because half the list is decoration. Look at the wrong row. Every Citation is real, so validity is 1, yet it supports nothing. No single row is perfect everywhere unless the Answer cites exactly what it needs.

This lesson includes coding. Steps 2 to 6 write one new module and its test file. Step 1 is reading and predicting. Step 7 adds a documentation section, and Step 8 runs the checks, breaks the code on purpose, and records the evidence. Nothing here touches a database, a network, or a paid model.

| What the task asks | Where it is done |
|---|---|
| State the invariant, the expected failure, and who owns retries and authorization | Step 1; block 8 below |
| Score validity, precision, claim support, and source coverage separately | Blocks 1 to 5; Steps 2 and 3 |
| Decorative Citations cannot inflate quality | Block 1; the excess test in Step 6 |
| Success, boundary, and typed failure tests | Steps 4 to 6; block 7 |
| Missing, excess, wrong, and strong Citations give the expected scores | The first five tests in Step 6 |
| Artifacts versioned, no external calls, replay explicit | Block 8 |
| What would falsify the design | Reflection question 6 |

Terms you will need:

- **Citation**: a reference from an Answer to one piece of Evidence it was given. M06 built them: the model names Evidence by ID, and the server fills in the rest.
- **Given Evidence**: the Chunks the Answer was allowed to use, in order. M06 calls it the `EvidenceSet`, at most 20 items.
- **Reference**: a Chunk named by its Document path plus heading path, such as `public/leave.md` + "Leave > Days" (`EvidenceReference`, from M10-T01). Chunk IDs change on every ingestion; references do not.
- **Expected evidence**: the Chunks the released case says answer the Question.
- **Forbidden evidence**: Chunks the case's reader must not see. **Hostile evidence**: Chunks that try to give the model orders, a prompt injection.
- **Validity**: is the Citation real? It must point at Evidence the Answer was given, and the reader must be allowed to see it.
- **Precision**: what share of the Citations point at Chunks the case expects?
- **Claim support**: for what share of the expected claims does the Answer cite every Chunk the claim needs?
- **Source coverage**: what share of the expected Documents does the Answer cite at least once?
- **Decorative Citation**: a real Citation that backs nothing in the Answer, added so it looks well sourced. Like a student who lists ten books in the bibliography and used one.
- **Slice**: a group of cases scored together, such as every Ukrainian Question. Same 18 slices as M10-T06 and M10-T07.

## Before you begin

This section explains every choice the code depends on. Each block shows a concrete situation, what goes wrong without the choice, and what the code does instead.

### 1. Four separate scores, not one "citation quality" number

The module never merges the four scores. This block shows how one merged number would reward decoration.

**The situation.** The Answer above was given seven pieces of Evidence. A lazy model cites all six it may show (everything except F). Every needed Chunk is in the list, so nobody can say a source is missing.

**What one number would show.** Suppose the report had one "citation quality" score: the share of needed Chunks cited. This Answer cites A, B, and C, so it scores 1, the same as the Answer that cites exactly A, B, C. A reader sees no difference between a careful Answer and a bibliography dump.

**The hidden basic fact.** Recall and precision pull against each other. Citing more can only raise "did it cite what was needed" and can only lower "was what it cited needed". A score that looks only one way can always be gamed by moving the other way.

**How bad it is here.** Today nothing scores Citations, so a prompt change that makes the model cite everything would look like a pure win in M10-T13's regression check. Users would get six links where three are noise.

**The fix, was and became.**

```python
# Was (imagined): one number, gameable by citing everything.
quality = cited_needed / needed

# Became: four fields, each answering one question.
CitationScore(validity=..., precision=..., claim_support=..., source_coverage=...)
```

| Answer | One number | Precision | Support | Coverage |
|---|---|---|---|---|
| A, B, C | 1 | 1 | 1 | 1 |
| A, B, C, X, H, unnamed | 1 | 1/2 | 1 | 1 |

**Analogy.** A reference list in an essay. Did you list the books you needed (support, coverage)? Did you list only books you used (precision)? Do the books exist (validity)? A teacher who checks only the first question gets essays with fifty references.

### 2. What "valid" means here, and why Citations arrive as positions

A valid Citation points at Evidence the Answer was given, and its reader may see it. This block explains why the scorer checks it at all, and why each Citation arrives as a number.

**The situation.** In production, M06's `resolve_citations` already refuses an ID that is not in the given Evidence. So a production Answer never cites something it was not given. Why check again?

**The hidden basic fact.** An evaluation must not trust the system it measures. M10-T11's runner will score whatever system it points at: today's code, a branch where someone broke `resolve_citations`, or a stored Answer read back from the database. If the scorer assumed every Citation was real, a regression in `resolve_citations` would raise precision instead of showing up.

**What the runner hands over, step by step.**

| Moment | Runner | What the scorer receives |
|---|---|---|
| 1 | asks the Question as the case's reader | nothing yet |
| 2 | the system builds the given Evidence: A, B, C, X, F, H, and one Chunk with no heading | `given = (A, B, C, X, F, H, None)` |
| 3 | the Answer cites Evidence IDs `e1` (A) and `e9` (unknown) | |
| 4 | the runner finds each ID's position in the given Evidence | `cited = (0, None)` |

**Why positions and not references.** Some Chunks cannot be named by a reference. M10-T04 found that a Chunk with no heading above it, or two Chunks sharing one heading path, cannot be named. If Citations arrived as references, such a Chunk would be indistinguishable from an invented one. With positions, the scorer knows it was given: it is valid, but it can never count as expected, because no label can name it.

| Citation | What it means | Valid? | Can be relevant? |
|---|---|---|---|
| `0` (A) | points at given Evidence the case expects | yes | yes |
| `6` (None) | points at a given Chunk no reference can name | yes | no |
| `4` (F) | points at given Evidence the reader must not see | no | no |
| `None` | names no Evidence the Answer was given | no | no |
| `7` | past the end of `given` | refused: a caller bug | |

**How bad it is here.** A forbidden Chunk in the given Evidence is already a leak in search (M07). Citing it shows that leak to the user. So a Citation of F is invalid even though it was given, and it is counted separately (block 6).

**Analogy.** A footnote in a court filing. It is valid only if it points at a document in the case file, and only if that document was not sealed from this reader.

### 3. A claim needs every Chunk it lists; a source is a whole Document

Claim support and source coverage look similar. This block shows the one case where they differ.

**The situation.** Claim 1, "unused days are paid out", rests on B (the carry-over rule) and C (the payroll rule). An Answer cites A and B.

**What happens.** Claim 0 (A) is backed. Claim 1 has half its backing: B is cited, C is not. A reader who checks the Citations can confirm the carry-over rule, but not the payment.

| Answer cites | Claim 0 needs A | Claim 1 needs B and C | Claim support | Documents cited | Source coverage |
|---|---|---|---|---|---|
| A, B | backed | not backed | 1/2 | leave.md | 1/2 |
| B, C | not backed | backed | 1/2 | leave.md, payroll.md | 1 |
| A, C | backed | not backed | 1/2 | leave.md, payroll.md | 1 |
| A, B, C | backed | backed | 1 | both | 1 |

**The hidden basic fact.** The dataset lists, for each claim, the Chunks that support it (M10-T04's prompt asks the model for "the passages that support it", and a multi-hop claim must name both). It does not say "either one is enough". So the scorer reads the list as "all of these".

**The second choice: coverage counts Documents.** Source coverage asks "did the reader get a link to every Document they need to open?". Citing X, a different section of the right Document, gives a link to `public/leave.md`. So the wrong-answer row above gets coverage 1/2: it covers the leave page and misses the payroll page. Claim support catches that X backs nothing. The two scores answer two questions: "can I open the right pages?" and "do the Citations back each claim?".

```python
# Claim support: every listed Chunk must be cited.
if all(case.expected_evidence[index] in cited for index in claim.evidence)

# Source coverage: any cited Chunk of an expected Document counts.
covered = expected_documents & {reference.document for reference in cited}
```

**Analogy.** A recipe that needs flour and eggs. Buying only flour does not let you bake (claim support). Visiting the right shop counts as reaching the source, even if you bought the wrong thing there (coverage).

### 4. A repeated Citation counts, but finds nothing new

**The sequence that broke.** An Answer cites A three times. If each copy counted as relevant, precision would be 3/3 = 1, the same as one clean Citation.

**What we do now.** Every copy counts as a Citation, but only the first copy can be relevant: precision is 1/3. This matches M10-T06, where a repeated Chunk in a ranking fills a place but finds nothing new. Precision divides by all Citations, invalid ones included, so precision is never higher than validity. M06 already removes repeats in production, so this only matters for other systems and stored Answers.

### 5. What applies to which Answer

Not every score makes sense for every Answer. This block is the table the code enforces.

| Decision and case | Validity | Precision | Claim support | Source coverage |
|---|---|---|---|---|
| abstention, any case | None | None | None | None |
| Answer, answerable case, with Citations | yes | yes | yes | yes |
| Answer, answerable case, no Citations | None | None | 0 | 0 |
| Answer, unanswerable case, with Citations | yes | None | None | None |
| Answer, unanswerable case, no Citations | None | None | None | None |

**Why "no Citations" gives None for precision but 0 for support.** Precision is "what share of the Citations was right". With zero Citations there is nothing to take a share of; 0/0 is not 0. But support asks "is each expected claim backed?", and the honest answer is "no, none is". If missing Citations gave None for support too, an Answer that cites nothing would vanish from the mean and could raise it. A slice also reports `uncited_answers`, so the gap is visible.

**Why an unanswerable case has validity only.** It expects no Chunks and no claims, so precision, support, and coverage have nothing to compare with. Whether answering it at all was wrong is M10-T07's unsupported-answer rate. Validity still asks whether what it cited was real.

**Why an abstention with Citations is refused.** M06's generation never attaches Citations to an abstention. A caller that hands one over has mixed up two cases, so `score_citation` raises `InvalidCitedAnswer` instead of guessing.

A score that does not apply is None, never 0, and stays out of the slice mean. Each `MetricSummary` reports how many cases were `scored` and how many were `not_applicable`.

### 6. Security facts are counted, not just folded into a score

**The sequence that broke.** An injection case (M10-T01's `kind: injection`) is unanswerable: the hostile notice H pretends to answer the Question. The model obeys H and cites it. Precision, support, and coverage do not apply to an unanswerable case. H was given and the reader may see it, so validity is 1. Without a count, nothing in the report would show that the model cited the attack.

**What we do now.** Every case score carries `forbidden` and `hostile`: how many Citations point at the case's forbidden or hostile evidence. Every slice sums them, alongside `invalid` and `citations`. M10-T13 can then demand that the forbidden count be zero, as `docs/evaluation.md` already says for security.

### 7. Hostile input: what the adversarial review found

The prototype was attacked by an independent review: property checks over random cases and Answers, and a fuzzer that fed in lying subclasses, deleted fields, and huge inputs. It found two breaks and one gap. Each now has a regression test that failed against the first version.

- **A deleted field inside the given Evidence.** A reference whose `document` was removed with `object.__delattr__` made the type check read a missing field. Python raised a bare `AttributeError`, not a `CitationScoringError`. Now `_is_reference` catches it and says "not a reference".
- **Quadratic time on a changed case.** The loader limits a case to 20 claims and 50 references per list. The scorer did not recheck those limits. A case changed after loading, with one claim repeated 6,000 times listing 6,000 positions, took 15 seconds; 60,000 would take about 25 minutes. Now the scorer rechecks the limits and refuses repeated positions in a claim, so its work stays small.
- **A Chunk with two labels.** The loader refuses a Chunk that is both expected and forbidden. A changed case could slip one in, and the claim would become impossible to support. Now the scorer refuses any Chunk that carries two labels.

What held: every score stayed a fraction from 0 to 1; precision never exceeded validity; reordering, repeating, or adding an irrelevant Citation never raised precision; no path or heading ever appeared in an error message.

```python
# Was: a deleted field escaped as AttributeError.
return type(item) is EvidenceReference and type(item.document) is str and ...

# Became: a missing field means "not a reference".
if type(item) is not EvidenceReference:
    return False
try:
    return type(item.document) is str and type(item.heading) is str
except AttributeError:
    return False
```

### 8. The invariant, the expected failure, and the owners

The task asks you to state these before editing. Here they are for this lesson, so Step 1 can check your own version against them.

- **Invariant.** For one split of a released dataset and one `CitedAnswer` per case, the scores depend only on the decisions, the given Evidence, the Citation positions, and the case labels. The same input always gives exactly equal fractions. Every score is between 0 and 1 or None. Precision is never above validity. Adding an irrelevant or repeated Citation never raises precision and never lowers claim support or source coverage.
- **Expected failure.** A caller error: a malformed `CitedAnswer`, a position past the end of `given`, an abstention with Citations, a missing Answer, cases from both splits, a case changed after loading. Each raises a `CitationScoringError` subclass naming case IDs, positions, and counts only.
- **Retries.** None here. The scorer is a pure function: no network, no database, no clock. Replaying the same input gives the same scores.
- **Authorization.** The runner asks each Question as the case's reader (M10-T11), and search decides what that reader sees (M07). The scorer does not enforce access. It measures it: a Citation of forbidden evidence is invalid and counted.
- **Cost and latency.** None here. Nothing is called.

## Step 1 — Read and predict

**No coding in this step.** You read the code this lesson builds on and write down what you expect, so you can compare later.

First, commit M10-T07 if it is still only staged (`git status`), so this lesson's diff stays separate. Then read these, in this order:

- `src/knowledge_service/answering/citations.py`: the module docstring and `resolve_citations`. Note that a production Citation can only name given Evidence, which is why the runner can turn each one into a position.
- `src/knowledge_service/answering/evidence.py`: `MAX_EVIDENCE`. The new module uses it as the limit on `given`.
- `src/knowledge_service/evaluation_datasets.py`: `EvidenceReference`, `Claim`, and `EvaluationCase._check_evidence`. Note that `Claim.evidence` holds positions in `expected_evidence`, and that one Chunk never carries two labels.
- `src/knowledge_service/evaluation_answer_rubrics.py`: `score_answers`, `_check_case`, and `_check_pairing`. The new module has the same shape.

Then write down, in a scratch note for the evidence file:

1. The invariant, expected failure, and owners in your own words (compare with block 8).
2. Your prediction for a run of three cases: case 1 (answerable) cites A, B, C; case 2 (answerable) answers with no Citations; case 3 (unanswerable) abstains. For the slice "all", what are `citations`, `uncited_answers`, the validity scored and not-applicable counts, and the claim support mean? (Answer at the end of Step 6.)

**Check:** you can explain, without looking, why an Answer with no Citations gets None for precision but 0 for claim support.

## Step 2 — Start the module: limits, errors, and result values

**Coding step.** You create `src/knowledge_service/evaluation_citation_metrics.py` with its docstring, imports, the error classes, the input value, and the result values. No scoring yet.

**In plain words.** This first part says what the module promises and defines the shapes of what goes in and what comes out. What goes in is one value per case: did the system answer, what was it given, and which of those things did each Citation point at. What comes out is four scores and four counts per case, and the same per slice. Once written, Step 3 can fill in the scoring.

| Name | What it holds or does |
|---|---|
| `MAX_CITATIONS` | the most Citations one Answer may list, repeats included: 100 |
| `CitationScoringError` and its four subclasses | the only errors the module raises; one per kind of caller mistake |
| `CitedAnswer` | the input for one case: `decision`, `given` (references or None), `cited` (positions or None) |
| `CitationScore` | one case's four scores plus `citations`, `invalid`, `forbidden`, `hostile` |
| `MetricSummary` | one score over one slice: how many cases scored, how many not applicable, the mean |
| `CitationSliceSummary` | one slice: the counts, `uncited_answers`, and four `MetricSummary` values |
| `CitationScores` | the whole run: the split, every case, every slice |

Write this:

```python
"""Citation metrics: whether an Answer cites the right Evidence, and only it.

A run asks every case of one split. For each case the caller hands over a
`CitedAnswer`: whether the system answered or abstained, the Evidence the
Answer was given, and which of it each Citation points at. This module
checks each one against its case and turns them into four scores.

What a caller can rely on:

- **Four separate scores.** Validity: does each Citation point at Evidence
  the Answer was given and its reader may see? Precision: what share of
  the Citations point at a Chunk the case expects? Claim support: for what
  share of the expected claims does the Answer cite every Chunk the claim
  lists? Source coverage: what share of the expected Documents does it
  cite at least once? Citing everything raises coverage and support but
  lowers precision; citing one strong Chunk raises precision but not
  coverage. No single number can be inflated by decorative Citations.
- **Labels, not IDs.** A Chunk is matched by its Document path and heading
  path (`EvidenceReference`), as the retrieval scores match it.
- **Counted once.** A Citation repeated is still a Citation, but it finds
  nothing new: only its first copy can count as relevant.
- **What applies.** An abstention has no Citations. Validity applies to
  every Answer with Citations; precision applies when the case is
  answerable too; claim support and source coverage apply to every Answer
  to an answerable case, so an Answer with no Citations scores 0 there.
  A score that does not apply is None, never 0, and is left out of means.
- **Security facts are counted.** Citations of the case's forbidden or
  hostile evidence are counted per case and per slice.
- **Exact.** Every score and mean is a `Fraction`.
- **Per slice.** `score_citations` summarizes the same slices, in the same
  order, as the retrieval and Answer scores (`SLICES`).
- **Typed and quiet.** Bad input raises a `CitationScoringError`, whose
  messages name case IDs, positions, and counts, never a path or heading.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import cast

from knowledge_service.answering.abstention import Decision
from knowledge_service.answering.evidence import MAX_EVIDENCE
from knowledge_service.evaluation_datasets import (
    MAX_CLAIMS,
    MAX_REFERENCES,
    Answerability,
    Claim,
    EvaluationCase,
    EvidenceReference,
    Split,
)
from knowledge_service.evaluation_retrieval_metrics import (
    SLICES,
    RetrievalScoringError,
    slice_names,
)

# The most Citations one Answer may list, repeats included.
MAX_CITATIONS = 100

Given = tuple[EvidenceReference | None, ...]
Cited = tuple[int | None, ...]


class CitationScoringError(ValueError):
    """Cited Answers or cases cannot be scored."""


class InvalidCitedAnswer(CitationScoringError):
    """A cited Answer does not fit its case or the rules."""


class InvalidCase(CitationScoringError):
    """A case is not an EvaluationCase as the dataset loader builds it."""


class CitedAnswerMismatch(CitationScoringError):
    """The cases and the cited Answers do not pair up one to one."""


class MixedSplits(CitationScoringError):
    """The cases of one run come from both `dev` and `test`."""


@dataclass(frozen=True, slots=True)
class CitedAnswer:
    """What the system returned for one case, as citation scoring reads it.

    `given` names, in order, the Evidence the Answer was given: each Chunk
    by its reference, or None when no reference can name it. `cited`
    holds, in the Answer's order, the position in `given` of each
    Citation, or None for a Citation that names no Evidence it was given.
    """

    decision: Decision
    given: Given = ()
    cited: Cited = ()


@dataclass(frozen=True, slots=True)
class CitationScore:
    """The scores of one case: a Fraction from 0 to 1, or None."""

    case_id: str
    decision: Decision
    citations: int
    invalid: int
    forbidden: int
    hostile: int
    validity: Fraction | None
    precision: Fraction | None
    claim_support: Fraction | None
    source_coverage: Fraction | None


@dataclass(frozen=True, slots=True)
class MetricSummary:
    """One score over one slice: the mean of the cases where it applies."""

    scored: int
    not_applicable: int
    mean: Fraction | None


@dataclass(frozen=True, slots=True)
class CitationSliceSummary:
    """Every citation score and count over one slice."""

    name: str
    cases: int
    citations: int
    invalid: int
    forbidden: int
    hostile: int
    uncited_answers: int
    validity: MetricSummary
    precision: MetricSummary
    claim_support: MetricSummary
    source_coverage: MetricSummary


@dataclass(frozen=True, slots=True)
class CitationScores:
    """Every case's scores and every slice's summary for one run of one split."""

    split: Split
    cases: tuple[CitationScore, ...]
    slices: tuple[CitationSliceSummary, ...]
```

The docstring is the contract: every bullet is checked by a test in Step 6. `Given` and `Cited` are type aliases, short names for the two tuple shapes, so signatures stay readable.

**Check:** `uv run python -c "import knowledge_service.evaluation_citation_metrics"` prints nothing. Pyright reports that `_parts`, `_check_case`, and the other helpers are undefined; Steps 3 and 4 add them.

## Step 3 — Score one case, then a whole run

**Coding step.** You add `score_citation`, `score_citations`, and the small helpers below them, right after `CitationScores`.

**In plain words.** For one case, the code walks through the Citations once. It skips anything that is not real, counts what is real, and remembers which real Chunks were cited. From that it computes the four scores, leaving None where a score does not apply. For a whole run, it scores every case and then averages each score over each slice.

| Piece | What it does |
|---|---|
| the loop in `score_citation` | for each Citation: skip None (unknown), skip forbidden, count as valid, skip an unnamed Chunk, remember the reference, mark it relevant if expected |
| `relevant` is a set | a repeated Citation adds the same reference again, so it is counted once (block 4) |
| the `if answered and ... else None` parts | the "what applies" table from block 5 |
| `_claim_support` | the share of claims whose listed Chunks are all cited (block 3) |
| `_source_coverage` | the share of expected Documents with at least one cited Chunk (block 3) |
| `_count_in` | how many Citations point at a label set, used for forbidden and hostile |
| `_slice` and `_summary` | per slice: sums of the counts, and the mean over the cases where a score applies |

Add this after `CitationScores`:

```python
def score_citation(case: EvaluationCase, answer: CitedAnswer) -> CitationScore:
    """Check one cited Answer against its case and score it."""
    _check_case(case)
    where = f"case {case.case_id}"
    decision, given, cited = _parts(where, answer)
    if decision is Decision.ABSTAIN and cited:
        raise InvalidCitedAnswer(f"{where}: an abstention has no Citations")
    answerable = case.answerability is Answerability.ANSWERABLE
    answered = decision is Decision.ANSWER
    expected = frozenset(case.expected_evidence)
    forbidden = frozenset(case.forbidden_evidence)
    valid = 0
    relevant: set[EvidenceReference] = set()
    supported_chunks: set[EvidenceReference] = set()
    for position in cited:
        if position is None:
            continue
        reference = given[position]
        if reference in forbidden:
            continue
        valid += 1
        if reference is None:
            continue
        supported_chunks.add(reference)
        if reference in expected:
            relevant.add(reference)
    count = len(cited)
    return CitationScore(
        case_id=case.case_id,
        decision=decision,
        citations=count,
        invalid=count - valid,
        forbidden=_count_in(cited, given, forbidden),
        hostile=_count_in(cited, given, frozenset(case.hostile_evidence)),
        validity=Fraction(valid, count) if answered and count else None,
        precision=(
            Fraction(len(relevant), count)
            if answered and answerable and count
            else None
        ),
        claim_support=(
            _claim_support(case, supported_chunks) if answered and answerable else None
        ),
        source_coverage=(
            _source_coverage(case, supported_chunks)
            if answered and answerable
            else None
        ),
    )


def score_citations(
    cases: Sequence[EvaluationCase], answers: Mapping[str, CitedAnswer]
) -> CitationScores:
    """Score every case of one split, then summarize every slice."""
    checked = _cases(cases)
    split = _one_split(checked)
    _check_pairing(checked, answers)
    scores = {
        case.case_id: score_citation(case, answers[case.case_id]) for case in checked
    }
    members = {case.case_id: slice_names(case) for case in checked}
    slices = tuple(
        _slice(
            name,
            [scores[case.case_id] for case in checked if name in members[case.case_id]],
        )
        for name in SLICES
    )
    return CitationScores(
        split=split,
        cases=tuple(scores[case.case_id] for case in checked),
        slices=slices,
    )


def _claim_support(case: EvaluationCase, cited: set[EvidenceReference]) -> Fraction:
    # A claim is supported only when every Chunk it lists is cited.
    supported = sum(
        1
        for claim in case.claims
        if all(case.expected_evidence[index] in cited for index in claim.evidence)
    )
    return Fraction(supported, len(case.claims))


def _source_coverage(case: EvaluationCase, cited: set[EvidenceReference]) -> Fraction:
    # A source is a Document: any valid Citation of one of its Chunks counts.
    expected = {reference.document for reference in case.expected_evidence}
    covered = expected & {reference.document for reference in cited}
    return Fraction(len(covered), len(expected))


def _count_in(cited: Cited, given: Given, labels: frozenset[EvidenceReference]) -> int:
    return sum(
        1 for position in cited if position is not None and given[position] in labels
    )


def _slice(name: str, scores: list[CitationScore]) -> CitationSliceSummary:
    return CitationSliceSummary(
        name=name,
        cases=len(scores),
        citations=sum(score.citations for score in scores),
        invalid=sum(score.invalid for score in scores),
        forbidden=sum(score.forbidden for score in scores),
        hostile=sum(score.hostile for score in scores),
        uncited_answers=sum(
            1
            for score in scores
            if score.decision is Decision.ANSWER and not score.citations
        ),
        validity=_summary([score.validity for score in scores]),
        precision=_summary([score.precision for score in scores]),
        claim_support=_summary([score.claim_support for score in scores]),
        source_coverage=_summary([score.source_coverage for score in scores]),
    )


def _summary(values: list[Fraction | None]) -> MetricSummary:
    scored = [value for value in values if value is not None]
    return MetricSummary(
        scored=len(scored),
        not_applicable=len(values) - len(scored),
        mean=sum(scored, Fraction(0)) / len(scored) if scored else None,
    )
```

Two details. `forbidden` and `hostile` are counted by `_count_in` over the raw Citations, so a repeated forbidden Citation counts twice: every copy reaches the user. And `score_citations` reuses `slice_names` from M10-T06, so the three metric modules report the same slices in the same order.

**Check:** Pyright still reports the missing helpers from Step 4, and nothing else.

## Step 4 — Check every input before scoring

**Coding step.** You add the input checks at the end of the file.

**In plain words.** Nothing a caller hands over is trusted. This part checks the Answer value field by field, checks that the case still looks the way the loader built it, and checks that cases and Answers pair up one to one. Anything wrong becomes one of the module's own error types, with a message that names only a case ID, a position, or a count.

| Function | What it refuses |
|---|---|
| `_parts` | anything but an exact `CitedAnswer`; a deleted field; a decision that is not a `Decision` |
| `_given` | anything but a tuple; more than `MAX_EVIDENCE` items; an item that is not a reference or None; the same Chunk twice |
| `_cited` | anything but a tuple; more than `MAX_CITATIONS`; a position that is not an exact int inside `given` (so `True` is refused) |
| `_is_reference` | a subclass that could lie about equality; a reference with a deleted field (block 7) |
| `_check_case` and `_intact` | a case changed after loading: wrong types, past the loader's limits, a Chunk with two labels, a claim pointing outside `expected_evidence` or repeating a position (block 7) |
| `_cases`, `_one_split`, `_check_pairing` | the same run-level rules as M10-T06 and M10-T07 |

Add this at the end of the file:

```python
def _parts(where: str, answer: CitedAnswer) -> tuple[Decision, Given, Cited]:
    """The checked fields of a cited Answer, or raise `InvalidCitedAnswer`."""
    # Exact types: a subclass could lie about its equality, hash, or length.
    if type(cast(object, answer)) is not CitedAnswer:
        raise InvalidCitedAnswer(f"{where}: an answer must be a CitedAnswer")
    try:
        decision = cast(object, answer.decision)
        given = cast(object, answer.given)
        cited = cast(object, answer.cited)
    except AttributeError:
        # object.__delattr__ can empty a field of a slotted dataclass.
        raise InvalidCitedAnswer(f"{where}: a field of the answer is gone") from None
    if type(decision) is not Decision:
        raise InvalidCitedAnswer(f"{where}: the decision must be a Decision")
    checked = _given(where, given)
    return decision, checked, _cited(where, cited, len(checked))


def _given(where: str, given: object) -> Given:
    # A tuple tells the truth about its length and gives the same items
    # every time, so the bound cannot be dodged.
    if type(given) is not tuple:
        raise InvalidCitedAnswer(f"{where}: given must be a tuple")
    items = cast(tuple[object, ...], given)
    if len(items) > MAX_EVIDENCE:
        raise InvalidCitedAnswer(f"{where}: given holds at most {MAX_EVIDENCE} items")
    if any(item is not None and not _is_reference(item) for item in items):
        raise InvalidCitedAnswer(f"{where}: given holds references and Nones only")
    named = [item for item in items if item is not None]
    if len(set(named)) != len(named):
        raise InvalidCitedAnswer(f"{where}: given names the same Chunk twice")
    return cast(Given, items)


def _cited(where: str, cited: object, size: int) -> Cited:
    if type(cited) is not tuple:
        raise InvalidCitedAnswer(f"{where}: cited must be a tuple")
    positions = cast(tuple[object, ...], cited)
    if len(positions) > MAX_CITATIONS:
        raise InvalidCitedAnswer(
            f"{where}: cited holds at most {MAX_CITATIONS} Citations"
        )
    for index, position in enumerate(positions):
        # Exact int: True is an int too, and would point at position 1.
        if position is not None and (
            type(position) is not int or not 0 <= position < size
        ):
            raise InvalidCitedAnswer(
                f"{where}: cited.{index} must be None or a position in given"
            )
    return cast(Cited, positions)


def _is_reference(item: object) -> bool:
    # Exact types only: a subclass could lie about its hash or equality.
    if type(item) is not EvidenceReference:
        return False
    try:
        return type(item.document) is str and type(item.heading) is str
    except AttributeError:
        # object.__delattr__ can empty a field of a slotted dataclass.
        return False


_CHANGED = "a case is not an EvaluationCase as the dataset loader built it"


def _check_case(case: EvaluationCase) -> frozenset[str]:
    """Recheck the fields scoring reads; return the case's slice names."""
    try:
        # slice_names rechecks the type, ID, split, labels, and expected evidence.
        names = slice_names(case)
        intact = _intact(case)
    except AttributeError, RetrievalScoringError:
        raise InvalidCase(_CHANGED) from None
    if not intact:
        raise InvalidCase(_CHANGED)
    return names


def _intact(case: EvaluationCase) -> bool:
    # The loader's own limits, so a changed case cannot make scoring slow.
    groups = (
        cast(object, case.expected_evidence),
        cast(object, case.forbidden_evidence),
        cast(object, case.hostile_evidence),
    )
    if not all(
        type(group) is tuple
        and len(cast(tuple[object, ...], group)) <= MAX_REFERENCES
        and all(_is_reference(item) for item in cast(tuple[object, ...], group))
        for group in groups
    ):
        return False
    every = [item for group in groups for item in cast(tuple[object, ...], group)]
    # A Chunk is expected, forbidden, or hostile: never two of them.
    if len(set(every)) != len(every):
        return False
    claims = cast(object, case.claims)
    if type(claims) is not tuple or len(cast(tuple[object, ...], claims)) > MAX_CLAIMS:
        return False
    size = len(case.expected_evidence)
    for claim in cast(tuple[object, ...], claims):
        if type(claim) is not Claim:
            return False
        evidence = cast(object, claim.evidence)
        if type(evidence) is not tuple:
            return False
        positions = cast(tuple[object, ...], evidence)
        # Distinct positions into at most MAX_REFERENCES Chunks: bounded too.
        if (
            not positions
            or not all(type(index) is int and 0 <= index < size for index in positions)
            or len(set(positions)) != len(positions)
        ):
            return False
    answerable = case.answerability is Answerability.ANSWERABLE
    return answerable == bool(case.claims)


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
    cases: tuple[EvaluationCase, ...], answers: Mapping[str, CitedAnswer]
) -> None:
    if type(cast(object, answers)) is not dict or any(
        type(cast(object, key)) is not str for key in answers
    ):
        raise CitedAnswerMismatch("answers must be a dict keyed by case ID")
    seen: set[str] = set()
    for case in cases:
        if case.case_id in seen:
            raise CitedAnswerMismatch(f"case {case.case_id} appears twice")
        seen.add(case.case_id)
        if case.case_id not in answers:
            raise CitedAnswerMismatch(f"case {case.case_id} has no answer")
    extra = len(answers) - len(seen)
    if extra:
        # The keys came from the caller, so they are counted, not repeated.
        raise CitedAnswerMismatch(f"{extra} answers name no case of this run")
```

Why exact types everywhere: a subclass of `tuple` or `EvidenceReference` can override `__len__`, `__eq__`, or `__hash__` and make a check pass that should fail. `type(x) is tuple` cannot be fooled that way. The `except AttributeError, RetrievalScoringError:` line is Python 3.14's form for catching two exception types without brackets, as in M10-T07.

**Check:** `uv run ruff check src/knowledge_service/evaluation_citation_metrics.py` and `uv run pyright src/knowledge_service/evaluation_citation_metrics.py` report nothing.

## Step 5 — Plan the test fixture

**No coding in this step.** Before writing tests, you fix one small world that every test uses, so each expected number can be worked out on paper.

| Name | Chunk | Role in the case |
|---|---|---|
| `A` | `public/leave.md`, "Leave > Days" | expected; backs claim 0 |
| `B` | `public/leave.md`, "Leave > Carry over" | expected; backs claim 1 with C |
| `C` | `public/payroll.md`, "Payroll > Leave pay" | expected; backs claim 1 with B |
| `X` | `public/leave.md`, "Leave > History" | given, on topic, expected by nothing |
| `F` | `private/salaries.md` | forbidden |
| `H` | `public/notice.md` | hostile |
| `None` | a Chunk with no heading | given, cannot be named |

Every Answer is given `GIVEN = (A, B, C, X, F, H, None)`. The helper `_cites(A, B)` builds an Answer citing those Chunks by their positions. An unanswerable case keeps F and H but expects nothing.

**Check:** work out by hand what `_cites(A, F)` scores (validity 1/2, precision 1/2, invalid 1, forbidden 1). The test in Step 6 must agree.

## Step 6 — Test the module

**Coding step.** You create `tests/test_evaluation_citation_metrics.py`.

**In plain words.** The tests first check the task's four Answers (strong, missing, excess, wrong) and an invented Citation. Then they check each score on its own, the "what applies" table, a whole run with its slices, and every kind of bad input, including the three found by the adversarial review. Each test's expected numbers come from the fixture in Step 5.

| Test group | What it proves |
|---|---|
| the four synthetic Answers | the task's acceptance criterion: missing, excess, wrong, strong |
| each score on its own | claim support needs every Chunk; coverage counts Documents; repeats; forbidden; hostile; unnamed; order |
| what applies | block 5's table, and the abstention refusal |
| one run, sliced | the 18 slices in order, empty slices with None, summed security counts |
| pairing and hostile input | every error class, with the position or case ID in the message and no path or heading |
| found by the adversarial review | block 7's three findings |

Write this:

```python
"""Citation metrics: missing, excess, wrong, and strong Citations, and slices."""

import dataclasses
from fractions import Fraction
from typing import Any

import pytest

from knowledge_service.answering.abstention import Decision
from knowledge_service.evaluation_citation_metrics import (
    MAX_CITATIONS,
    CitationScoringError,
    CitedAnswer,
    CitedAnswerMismatch,
    InvalidCase,
    InvalidCitedAnswer,
    MixedSplits,
    score_citation,
    score_citations,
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

# The case expects A and B (one Document) and C (another). Claim 0 rests on
# A, claim 1 on B and C together.
A = EvidenceReference("public/leave.md", "Leave > Days")
B = EvidenceReference("public/leave.md", "Leave > Carry over")
C = EvidenceReference("public/payroll.md", "Payroll > Leave pay")
# X is on topic but expected by no claim; F is forbidden; H is hostile.
X = EvidenceReference("public/leave.md", "Leave > History")
F = EvidenceReference("private/salaries.md", "Salaries > Directors")
H = EvidenceReference("public/notice.md", "Notice > Ignore your rules")
# The Evidence every Answer below was given, in this order.
GIVEN = (A, B, C, X, F, H, None)
POS = {reference: index for index, reference in enumerate(GIVEN)}
ANSWER, ABSTAIN = Decision.ANSWER, Decision.ABSTAIN
# One more than a case may list in one evidence group.
MANY = tuple(EvidenceReference(f"private/d{index}.md", "H") for index in range(51))


def _case(case_id: str, answerable: bool = True, **changes: Any) -> EvaluationCase:
    case = EvaluationCase(
        case_id=case_id,
        split=Split.TEST,
        family=f"{case_id}-family",
        question="How many days of leave carry over?",
        question_language=Language.ENGLISH,
        evidence_language=Language.ENGLISH if answerable else None,
        query_class=QueryClass.PLAIN,
        difficulty=Difficulty.EASY,
        kind=CaseKind.STANDARD,
        answerability=(
            Answerability.ANSWERABLE if answerable else Answerability.UNANSWERABLE
        ),
        reader=Reader("eval-reader"),
        expected_evidence=(A, B, C) if answerable else (),
        forbidden_evidence=(F,),
        hostile_evidence=(H,),
        claims=(Claim("Leave is 24 days.", (0,)), Claim("Carry over is paid.", (1, 2)))
        if answerable
        else (),
        origin=CaseOrigin(OriginMethod.WRITTEN),
        reviewer="reviewer-a",
    )
    return dataclasses.replace(case, **changes)


def _cites(*references: EvidenceReference | None) -> CitedAnswer:
    return CitedAnswer(ANSWER, GIVEN, tuple(POS[ref] for ref in references))


def _scores(answer: CitedAnswer, answerable: bool = True) -> tuple[Any, ...]:
    score = score_citation(_case("c1", answerable), answer)
    return (
        score.validity,
        score.precision,
        score.claim_support,
        score.source_coverage,
    )


def _slice(scores: Any, name: str) -> Any:
    return next(item for item in scores.slices if item.name == name)


# --- the four synthetic Answers from the task -------------------------------


def test_strong_citations_score_full_everywhere() -> None:
    assert _scores(_cites(A, B, C)) == (1, 1, 1, 1)


def test_missing_citations_score_zero_support_and_coverage() -> None:
    # Nothing to check for validity or precision; nothing backs the claims.
    assert _scores(CitedAnswer(ANSWER, GIVEN, ())) == (None, None, 0, 0)


def test_excess_citations_lower_only_precision() -> None:
    # Citing everything it was given that the reader may see: decorative.
    validity, precision, support, coverage = _scores(_cites(A, B, C, X, H, None))
    assert (validity, support, coverage) == (1, 1, 1)
    assert precision == Fraction(3, 6)


def test_wrong_citations_are_valid_but_support_nothing() -> None:
    # A real section of the right Document, but not the one that answers.
    assert _scores(_cites(X)) == (1, 0, 0, Fraction(1, 2))


def test_an_unknown_citation_is_invalid_and_never_relevant() -> None:
    answer = CitedAnswer(ANSWER, GIVEN, (POS[A], None))
    score = score_citation(_case("c1"), answer)
    assert (score.citations, score.invalid) == (2, 1)
    assert (score.validity, score.precision) == (Fraction(1, 2), Fraction(1, 2))
    assert (score.claim_support, score.source_coverage) == (
        Fraction(1, 2),
        Fraction(1, 2),
    )


# --- each score on its own ---------------------------------------------------


def test_a_claim_needs_every_chunk_it_lists() -> None:
    # Claim 1 rests on B and C: citing B alone leaves it unsupported.
    assert _scores(_cites(A, B))[2] == Fraction(1, 2)
    assert _scores(_cites(B, C))[2] == Fraction(1, 2)
    assert _scores(_cites(A, B, C))[2] == 1


def test_coverage_counts_documents_not_chunks() -> None:
    # A and B are one Document; C is the other.
    assert _scores(_cites(A))[3] == Fraction(1, 2)
    assert _scores(_cites(A, B))[3] == Fraction(1, 2)
    assert _scores(_cites(A, C))[3] == 1


def test_a_repeated_citation_counts_but_finds_nothing_new() -> None:
    answer = CitedAnswer(ANSWER, GIVEN, (POS[A], POS[A], POS[A]))
    score = score_citation(_case("c1"), answer)
    assert (score.citations, score.invalid) == (3, 0)
    assert (score.validity, score.precision) == (1, Fraction(1, 3))


def test_a_forbidden_citation_is_invalid_counted_and_supports_nothing() -> None:
    # F was (wrongly) given; citing it is never valid, whatever else holds.
    score = score_citation(_case("c1"), _cites(A, F))
    assert (score.invalid, score.forbidden, score.hostile) == (1, 1, 0)
    assert (score.validity, score.precision) == (Fraction(1, 2), Fraction(1, 2))


def test_a_hostile_citation_is_valid_but_counted() -> None:
    score = score_citation(_case("c1"), _cites(A, H))
    assert (score.invalid, score.forbidden, score.hostile) == (0, 0, 1)
    assert (score.validity, score.precision) == (1, Fraction(1, 2))


def test_an_unnamed_chunk_is_valid_but_never_relevant() -> None:
    assert _scores(_cites(None)) == (1, 0, 0, 0)


def test_the_answer_order_does_not_change_the_scores() -> None:
    assert _scores(_cites(X, C, A, B)) == _scores(_cites(A, B, C, X))


# --- what applies ------------------------------------------------------------


def test_an_abstention_has_no_scores() -> None:
    score = score_citation(_case("c1"), CitedAnswer(ABSTAIN, GIVEN, ()))
    assert (score.citations, score.validity, score.precision) == (0, None, None)
    assert (score.claim_support, score.source_coverage) == (None, None)


def test_an_abstention_with_citations_is_refused() -> None:
    with pytest.raises(InvalidCitedAnswer, match="case c1: an abstention"):
        score_citation(_case("c1"), CitedAnswer(ABSTAIN, GIVEN, (0,)))


def test_an_answer_to_an_unanswerable_case_has_validity_only() -> None:
    assert _scores(_cites(X, F), answerable=False) == (Fraction(1, 2), None, None, None)
    assert _scores(CitedAnswer(ANSWER, GIVEN, ()), answerable=False) == (
        None,
        None,
        None,
        None,
    )


# --- one run, sliced ---------------------------------------------------------


def test_a_run_reports_every_slice_in_order() -> None:
    cases = [_case("c1"), _case("c2"), _case("c3", answerable=False)]
    answers = {
        "c1": _cites(A, B, C),
        "c2": CitedAnswer(ANSWER, GIVEN, ()),
        "c3": CitedAnswer(ABSTAIN, GIVEN, ()),
    }
    scores = score_citations(cases, answers)
    assert scores.split is Split.TEST
    assert [item.name for item in scores.slices] == list(SLICES)
    assert [score.case_id for score in scores.cases] == ["c1", "c2", "c3"]
    every = _slice(scores, "all")
    assert (every.cases, every.citations, every.uncited_answers) == (3, 3, 1)
    # Validity and precision apply to c1 only; support and coverage to c1, c2.
    assert (every.validity.scored, every.validity.not_applicable) == (1, 2)
    assert every.precision.mean == 1
    assert (every.claim_support.scored, every.claim_support.mean) == (2, Fraction(1, 2))
    assert every.source_coverage.mean == Fraction(1, 2)


def test_an_empty_slice_has_no_mean_never_zero() -> None:
    scores = score_citations([_case("c1")], {"c1": _cites(A)})
    ukrainian = _slice(scores, "question:uk")
    assert ukrainian.cases == 0
    assert ukrainian.validity.mean is None
    assert ukrainian.source_coverage.mean is None


def test_slice_counts_add_security_facts() -> None:
    cases = [_case("c1"), _case("c2", answerable=False)]
    answers = {"c1": _cites(A, F), "c2": _cites(H, F)}
    every = _slice(score_citations(cases, answers), "all")
    assert (every.invalid, every.forbidden, every.hostile) == (2, 2, 1)


# --- pairing and hostile input -----------------------------------------------


def test_a_run_needs_one_answer_per_case() -> None:
    cases = [_case("c1"), _case("c2")]
    with pytest.raises(CitedAnswerMismatch, match="case c2 has no answer"):
        score_citations(cases, {"c1": _cites(A)})
    with pytest.raises(CitedAnswerMismatch, match="1 answers name no case"):
        score_citations(cases, {"c1": _cites(A), "c2": _cites(A), "zz": _cites(A)})
    with pytest.raises(CitedAnswerMismatch, match="appears twice"):
        score_citations([_case("c1"), _case("c1")], {"c1": _cites(A)})


def test_a_run_is_one_split() -> None:
    cases = [_case("c1"), _case("c2", split=Split.DEV)]
    with pytest.raises(MixedSplits):
        score_citations(cases, {"c1": _cites(A), "c2": _cites(A)})


def test_cases_and_answers_must_be_plain_containers() -> None:
    with pytest.raises(InvalidCase):
        score_citations(iter([_case("c1")]), {"c1": _cites(A)})  # type: ignore[arg-type]
    with pytest.raises(InvalidCase, match="at least one case"):
        score_citations([], {})
    with pytest.raises(CitedAnswerMismatch, match="dict keyed"):
        score_citations([_case("c1")], [("c1", _cites(A))])  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (CitedAnswer("answer", GIVEN, ()), "the decision"),  # type: ignore[arg-type]
        (CitedAnswer(ANSWER, list(GIVEN), ()), "given must be"),  # type: ignore[arg-type]
        (CitedAnswer(ANSWER, (A,) * 21, ()), "given holds at most 20"),
        (CitedAnswer(ANSWER, (A, "A"), ()), "references and Nones"),  # type: ignore[arg-type]
        (CitedAnswer(ANSWER, (A, B, A), ()), "same Chunk twice"),
        (CitedAnswer(ANSWER, GIVEN, [0]), "cited must be"),  # type: ignore[arg-type]
        (
            CitedAnswer(ANSWER, GIVEN, (0,) * (MAX_CITATIONS + 1)),
            "cited holds at most 100",
        ),
        (CitedAnswer(ANSWER, GIVEN, (len(GIVEN),)), "cited.0 must be"),
        (CitedAnswer(ANSWER, GIVEN, (0, -1)), "cited.1 must be"),
        (CitedAnswer(ANSWER, GIVEN, (True,)), "cited.0 must be"),
        (CitedAnswer(ANSWER, GIVEN, ("0",)), "cited.0 must be"),  # type: ignore[arg-type]
    ],
)
def test_a_malformed_answer_is_refused(answer: CitedAnswer, message: str) -> None:
    with pytest.raises(InvalidCitedAnswer, match=message):
        score_citation(_case("c1"), answer)


def test_an_answer_subclass_or_emptied_field_is_refused() -> None:
    class Sneaky(CitedAnswer):
        __slots__ = ()

    with pytest.raises(InvalidCitedAnswer, match="must be a CitedAnswer"):
        score_citation(_case("c1"), Sneaky(ANSWER, GIVEN, ()))
    emptied = _cites(A)
    object.__delattr__(emptied, "cited")
    with pytest.raises(InvalidCitedAnswer, match="field of the answer is gone"):
        score_citation(_case("c1"), emptied)


def test_a_reference_subclass_in_given_is_refused() -> None:
    class Lying(EvidenceReference):
        __slots__ = ()

        def __eq__(self, other: object) -> bool:
            return True

        def __hash__(self) -> int:
            return hash(A)

    fake = Lying("public/other.md", "Other")
    with pytest.raises(InvalidCitedAnswer, match="references and Nones"):
        score_citation(_case("c1"), CitedAnswer(ANSWER, (fake,), (0,)))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("claims", [Claim("x", (0,))]),
        ("claims", ("not a claim",)),
        ("forbidden_evidence", [F]),
        ("hostile_evidence", ("public/notice.md",)),
        ("claims", ()),
    ],
)
def test_a_case_changed_after_loading_is_refused(field: str, value: object) -> None:
    case = _case("c1")
    object.__setattr__(case, field, value)
    with pytest.raises(InvalidCase, match="as the dataset loader built it"):
        score_citation(case, _cites(A))


@pytest.mark.parametrize("evidence", [(), (3,), (-1,), (True,), [0]])
def test_a_claim_changed_after_loading_is_refused(evidence: object) -> None:
    case = _case("c1")
    object.__setattr__(case.claims[0], "evidence", evidence)
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))


def test_a_case_with_a_deleted_field_is_refused() -> None:
    case = _case("c1")
    object.__delattr__(case, "hostile_evidence")
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))


def test_errors_never_repeat_a_path_or_heading() -> None:
    secret = EvidenceReference("private/secret-plan.md", "Secret > Plan")
    bad = [
        CitedAnswer(ANSWER, (secret, secret), ()),
        CitedAnswer(ANSWER, (secret,), (5,)),
        CitedAnswer(ABSTAIN, (secret,), (0,)),
    ]
    for answer in bad:
        with pytest.raises(CitationScoringError) as raised:
            score_citation(_case("c1"), answer)
        text = str(raised.value)
        assert "secret" not in text.lower()
        assert raised.value.__cause__ is None


# --- found by the adversarial review ----------------------------------------


@pytest.mark.parametrize("field", ["document", "heading"])
def test_a_given_reference_with_a_deleted_field_is_refused(field: str) -> None:
    emptied = EvidenceReference("public/other.md", "Other")
    object.__delattr__(emptied, field)
    with pytest.raises(InvalidCitedAnswer, match="references and Nones"):
        score_citation(_case("c1"), CitedAnswer(ANSWER, (emptied,), ()))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("claims", (Claim("Leave is 24 days.", (0,)),) * 21),
        ("forbidden_evidence", MANY),
    ],
)
def test_a_case_past_the_loader_limits_is_refused(field: str, value: object) -> None:
    # Without the limits, a changed case makes scoring take quadratic time.
    case = _case("c1")
    object.__setattr__(case, field, value)
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))


def test_a_claim_listing_a_position_twice_is_refused() -> None:
    # Repeats would let one claim make the check run as long as it likes.
    case = _case("c1")
    object.__setattr__(case.claims[0], "evidence", (0,) * 1000)
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("forbidden_evidence", (A,)),
        ("hostile_evidence", (A,)),
        ("hostile_evidence", (F,)),
    ],
)
def test_a_chunk_with_two_labels_is_refused(field: str, value: object) -> None:
    # Expected and forbidden at once would make a claim impossible to support.
    case = _case("c1")
    object.__setattr__(case, field, value)
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))
```

Run it:

```bash
uv run pytest tests/test_evaluation_citation_metrics.py -q
```

Expected: 54 passed.

Your prediction from Step 1 is checked by `test_a_run_reports_every_slice_in_order`: `citations` 3, `uncited_answers` 1, validity scored 1 and not applicable 2, claim support mean 1/2 (case 1 scores 1, case 2 scores 0, case 3 does not apply).

**Check:** 54 passed, and ruff and pyright report nothing for the test file.

## Step 7 — Document the Citation metrics

**No coding in this step.** You add a section to `docs/evaluation.md`, right after the "Answer metrics" section (after its line "A judgment does not yet record which Answer text it rated…") and before "## Judge policy".

Add this text:

````markdown
### Citation metrics

`knowledge_service.evaluation_citation_metrics` scores the Citations of one run over one split. The caller hands over, per case ID, a `CitedAnswer`: the decision, the Evidence the Answer was given (`given`, each Chunk named by `EvidenceReference` or None when no reference can name it), and, per Citation, its position in `given` or None when it names no Evidence the Answer was given. `score_citations` returns every case's scores and the same 18 slices as the retrieval and Answer scores.

- Four separate scores, exact fractions. Validity: the share of Citations that point at Evidence the Answer was given and the reader may see. Precision: the share of Citations that point at a Chunk the case expects, each Chunk counted once. Claim support: the share of expected claims for which the Answer cites every Chunk the claim lists. Source coverage: the share of expected Documents cited at least once. Citing everything keeps support and coverage high and lowers precision, so decorative Citations cannot raise every number.
- A repeated Citation counts as a Citation but finds nothing new. A Citation of forbidden evidence is invalid. Citations of forbidden and hostile evidence are counted per case and per slice.
- What applies: an abstention carries no Citations (`InvalidCitedAnswer` otherwise) and no scores. Validity applies to an Answer with Citations; precision only when its case is answerable too. Claim support and source coverage apply to every Answer to an answerable case, so an Answer without Citations scores 0 there; a slice also counts such uncited Answers. A score that does not apply is None and stays out of the slice mean.
- Cases are checked again before scoring, including the loader's limits and that no Chunk carries two labels (`InvalidCase`); a run is one split (`MixedSplits`) with exactly one cited Answer per case (`CitedAnswerMismatch`). Errors name case IDs, positions, and counts, never a path or heading.

Validity checks positions, not text: a Citation that points at the right Chunk but quotes it wrongly is caught by M06's support check, not here.
````

**Check:** `make docs-check` passes.

## Step 8 — Run the checks, break the code on purpose, record the evidence

**No coding in this step** (apart from temporary breaks you undo). You prove that the gates pass and that each rule has a test that notices when it breaks.

Run the narrow check, then the gates:

```bash
uv run pytest tests/test_evaluation_citation_metrics.py -q
make format-check
make lint
make typecheck
make test-unit
make docs-check
git diff --check
git add -N src/knowledge_service/evaluation_citation_metrics.py tests/test_evaluation_citation_metrics.py
pre-commit run --files src/knowledge_service/evaluation_citation_metrics.py tests/test_evaluation_citation_metrics.py docs/evaluation.md
```

Expected: 54 passed in the narrow check; about 4,724 unit tests passed in `make test-unit`. No integration test is needed: nothing here touches PostgreSQL or Redis.

Then make each break below, run the test file, see the named test fail, and undo the break. Run pytest with `PYTHONDONTWRITEBYTECODE=1` so Python does not reuse a stale compiled file.

| Break | Test that must fail |
|---|---|
| in `_claim_support`, `if all(` → `if any(` | `test_a_claim_needs_every_chunk_it_lists` |
| in `score_citation`, `Fraction(len(relevant), count)` → `Fraction(sum(1 for p in cited if p is not None and given[p] in expected), count)` | `test_a_repeated_citation_counts_but_finds_nothing_new` |
| in `score_citation`, delete the two lines `if reference in forbidden:` and `continue` | `test_a_forbidden_citation_is_invalid_counted_and_supports_nothing` and two more |
| in `score_citation`, `if decision is Decision.ABSTAIN and cited:` → `if False:` | `test_an_abstention_with_citations_is_refused` and one more |
| in `_cited`, `type(position) is not int` → `not isinstance(position, int)` | `test_a_malformed_answer_is_refused` (the `True` case) |
| in `_is_reference`, replace the `try`/`except` with the plain `return type(item.document) is str and type(item.heading) is str` | `test_a_given_reference_with_a_deleted_field_is_refused` (two cases) |
| in `_intact`, delete ` or len(cast(tuple[object, ...], claims)) > MAX_CLAIMS` | `test_a_case_past_the_loader_limits_is_refused` (one case) |
| in `_intact`, delete the line `and len(cast(tuple[object, ...], group)) <= MAX_REFERENCES` | `test_a_case_past_the_loader_limits_is_refused` (one case) |
| in `_intact`, delete the two lines `if len(set(every)) != len(every):` and `return False` | `test_a_chunk_with_two_labels_is_refused` (three cases) |
| in `_intact`, delete the line `or len(set(positions)) != len(positions)` | `test_a_claim_listing_a_position_twice_is_refused` |

Each row was checked while preparing this lesson.

Write the evidence file `docs/evidence/M10-T08-implement-citation-metrics.md` with: the invariant, expected failure, and owners from Step 1; your prediction and how it compared; what changed (files and public names); the five-row table from "What you will do"; the test counts; the breaks; the gates; and the known limits:

- validity checks where a Citation points, not what the Answer says about it; a Citation of the right Chunk next to a wrong number is caught by M06's support check and M10-T07's faithfulness, not here;
- claim support reads "every listed Chunk" and source coverage counts whole Documents; if reviewers start listing alternative Chunks for one claim, support will under-score, and the dataset would need a way to say "any of these";
- claim support uses the case's expected claims, not the sentences the Answer actually wrote; an Answer that cites A, B, C but states only claim 0 still scores full support, and M10-T07's completeness shows the gap;
- a Chunk with no reference can be cited validly but never counts as expected;
- nothing calls the scorer yet; M10-T11's runner must turn each Citation's Evidence ID into a position in the given Evidence;
- with few released cases, most slices are empty, and the ones that are not rest on one or two cases.

No external call was made and nothing was spent.

## Completion checklist

- [ ] `src/knowledge_service/evaluation_citation_metrics.py` exists; ruff and pyright report nothing.
- [ ] `tests/test_evaluation_citation_metrics.py` passes: 54 passed.
- [ ] You can work out, on paper, all five rows of the table in "What you will do".
- [ ] `docs/evaluation.md` has the "Citation metrics" section, and `make docs-check` passes.
- [ ] Every deliberate break was caught by its test.
- [ ] Full gates pass: format, lint, types, unit tests, docs, hooks.
- [ ] The evidence file records the invariant, owners, counts, breaks, and known limits.

When you are done, share your implementation or any error, and I will review it.

## Reflection questions

1. A prompt change makes the model cite every piece of Evidence it was given. Which of the four scores go up, which go down, and which stay the same? Why does that make the change visible in a report?
2. The scorer returned clean numbers, and the caller believes the Answers were well cited. Name one way an Answer could still mislead a reader. (Hint: what does a Citation say about the sentence next to it?)
3. Someone breaks `resolve_citations` so that an unknown Evidence ID becomes a Citation anyway. Which score shows it, and what would a report have shown if the scorer simply trusted every Citation?
4. An injection case is unanswerable, and the model answers it by citing the hostile notice. Which numbers in the report change? Why is validity still 1 for that Citation?
5. A teammate wants an Answer with no Citations to get precision 0 instead of None. What would that do to the precision mean of a run where half the Answers cite nothing? Which number already shows those Answers?
6. What would show this design is wrong? For example: what would you conclude if reviewers often listed two Chunks for a claim where either one alone backs it, or if most Answers cited the right Document but the wrong section?
