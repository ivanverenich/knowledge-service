# M10-T10 — Calibrate judge against humans

Task: [M10-T10 — Calibrate judge against humans](../curriculum/milestones/M10-evaluation-and-observability/M10-T10-calibrate-judge-against-humans.md)

Українська версія: [M10-T10-calibrate-judge-against-humans.uk.md](M10-T10-calibrate-judge-against-humans.uk.md)

## What you will do

In M10-T09 you built a judge: a model that grades each Answer with the rubric's words. Nobody knows yet whether its grades match what a careful person would say. This lesson builds the tool that finds out: people grade the same Answers blindly, and the tool measures how often the judge agrees with them, and how often they agree with each other.

A concrete example. Thirty Answers are graded for correctness. You give `partial` to ten of them and `full` to the other twenty. The judge says `full` to all thirty. They agree on 20 of 30, which sounds like 67%. But a judge that never says anything except `full` has learned nothing; it agrees only because most Answers happen to be good. The tool reports this honestly: raw agreement 0.667, **Cohen's kappa** 0, and "the judge is one third of a level more lenient than you". It also lists the ten Answers where you differ, by case ID, so you can read them and decide whether the judge or the rubric is at fault.

This lesson includes coding. Steps 2 to 8 write one new module, `evaluation_calibration.py`. Step 9 writes its tests, Step 10 documents it, and Step 11 runs the checks, breaks the code on purpose, and records the evidence. Step 1 is reading and predicting. Nothing calls a model or the network, and nothing is spent.

What this lesson does not do yet, and why (block 1 explains it in full):

- **No real Answers exist yet.** The runner that asks the system every case's question is M10-T11. Today you build the tool and prove it on test data; the real calibration on your private Confluence cases runs after M10-T11.
- **The second bilingual reviewer is deferred.** You are reviewer one. The tool already handles a second rater; their ratings are collected later.

| What the task asks | Where it is done |
|---|---|
| State the invariant, the expected failure, and who owns retries and authorization | Step 1; block 10 |
| Blinded ratings from two reviewers | Blocks 3 and 4; Steps 3 and 4. Second reviewer deferred (block 1) |
| 30–50 cases | Block 2; Step 3 (`MIN_ITEMS`, `MAX_ITEMS`) |
| Measure agreement and judge disagreement | Blocks 5 and 6; Step 6 |
| Success, boundary, and typed failure tests | Step 9 |
| A report documenting disagreements, rubric changes, and remaining bias | Blocks 7 and 8; Steps 6 and 11 |
| Artifacts versioned and redacted, calls bounded, replay explicit | Blocks 4, 7, 9; Step 11 |
| What would falsify the design | Reflection question 6 |

Terms you will need:

- **Calibration**: checking a measuring tool against a trusted reference. A kitchen scale is calibrated with a known 1 kg weight; the judge is calibrated with people's grades.
- **Rater**: one person who grades Answers, named by a pseudonym such as `reviewer-one`. In the numbers, the judge is a rater too, named `judge`.
- **Unit**: one single grade. An answerable item has a correctness unit, one completeness unit per expected claim, and a faithfulness unit. An Answer to an unanswerable case has only a faithfulness unit.
- **Raw agreement**: the share of units where two raters gave the same value.
- **Chance agreement**: how often two raters would agree by luck alone, if each kept their own mix of values but handed them out at random.
- **Cohen's kappa**: agreement with luck taken out. 1 means perfect agreement, 0 means no better than luck, below 0 means worse than luck.
- **Mean difference**: the second rater's value minus the first's, averaged over units, in rubric levels (none = 0, partial = 1, full = 2). Above 0 means the second rater is more lenient.
- **Slice**: a subset of the items, such as only Ukrainian questions. Numbers per slice show a bias that the total hides.
- **Blinded**: the rater sees only what is needed to grade, not the case's labels, the judge's grade, or another rater's grade.
- **HMAC**: a fingerprint made with a secret key. Without the key, nobody can rebuild it, like a wax seal stamped with a ring only you own.
- **Stale rating**: a grade given for text that has since changed.

## Before you begin

This section explains every choice the code depends on. Each block shows a concrete situation, what goes wrong without the choice, and what the code does instead.

### 1. What can be calibrated today, and what waits

The task asks two bilingual reviewers to grade 30–50 cases. This block explains why this lesson builds the tool and proves it on test data instead.

**The situation.** On 13 December the project has 3 released Evaluation Cases (`public-corpus-cases-v1`), no Answers produced by the system for them, and no live judge run. There is no second bilingual reviewer.

**What would happen if we tried a real calibration now.** Three cases are far below 30. Without Answers there is nothing to grade. Writing Answers by hand would calibrate the judge on text the system never produced, which tells us little about real runs.

**The hidden basic fact.** Calibration compares two graders on the same objects. Both the objects (real Answers from M10-T11) and the second grader (another person) must exist first. The tool, though, does not depend on either: its inputs are a list of Answers, rating files, and a judge run.

**What we do now.** The module and its tests are complete and run on test data. The real calibration runs after M10-T11, on your private Confluence cases. The second reviewer's ratings are recorded as deferred, the way the Confluence lessons were. Because the corpus is private, every sheet and rating file stays in the Git-ignored `datasets/private/calibration/`, and only numbers and case IDs leave it.

### 2. Which 30 to 50 Answers: picked by a seed, not by hand

M10-T11 will produce about 200 Answers; people can grade 30 to 50. This block shows why the tool picks them.

**The situation.** You choose 40 Answers to grade. Without noticing, you choose the ones you find interesting: long Ukrainian answers about bank statements. English questions and unanswerable cases are barely there.

**What goes wrong.** The calibration then says how the judge does on interesting Ukrainian Answers. It says nothing about English, cross-language, or unanswerable cases, yet the number is quoted for all of them.

**The fix.** `pick_items` sorts the Answers into groups by question language, evidence language, and whether the case is answerable. It then takes turns: one from each group, then the next one from each group, until it has the count. Inside a group, the order comes from a hash of the seed and the case ID, so the same seed always picks the same Answers, and nobody chooses them by hand.

| Turn | uk→uk answerable | en→en answerable | uk→en answerable | unanswerable |
|---|---|---|---|---|
| 1 | takes one | takes one | takes one | takes one |
| 2 | takes one | takes one | takes one | takes one |
| ... | until the group is empty, then skipped | ... | ... | ... |

The count must be 30 to 50; anything else raises `CalibrationError`.

### 3. Blinding the person: what the sheet shows, and why the item has a secret name

People are influenced by labels just as models are. This block shows three leaks and how the sheet closes them.

**The situation.** The released case IDs look like `public-corpus-seed1-n1-cross-language-en-001`. A sheet that shows the ID tells the rater "this is a cross-language case", which invites a harsher eye. A sheet that shows the judge's grade invites agreement with it. A sheet that shows the other reviewer's grade turns two opinions into one.

**What goes wrong.** Each leak pushes the human grade toward something it should be compared with. The agreement numbers rise, and the judge looks better than it is.

**The hidden basic fact.** A plain hash of the case ID does not hide it. Anyone with the dataset can hash every case ID and match the results. The first version of this module did exactly that, and the adversarial review rebuilt every key from the case IDs in one line.

**The fix.**

- The sheet shows exactly what the judge read: the Question, the Answer, the numbered expected claims, and the numbered Evidence texts. It reuses the judge's own `build_request` checks, so both see the same text within the same limits.
- An item is named by `item_key`: an **HMAC** of the rater and the case ID with a secret that only the organiser keeps. Without the secret a key names nothing.
- The key includes the rater, so two raters see different keys, and since items are sorted by key, in a different order. They cannot compare notes by item.

```python
# Was (first version): anyone with the case IDs can rebuild the key.
hashlib.sha256(f"{rater}\n{case_id}".encode()).hexdigest()[:12]

# Became: the key needs the organiser's secret.
hmac.new(secret, f"{rater}\n{case_id}".encode(), hashlib.sha256).hexdigest()[:12]
```

One honest limit: you are reviewer one, and you reviewed these cases yourself in M10-T05. You may recognise a Question. The sheet cannot blind you to your own memory; the second reviewer is the one who is fully blind. The report records this as remaining bias.

The sheet also keeps hostile text from breaking its layout. Each text sits in a fenced block whose fence is longer than any run of backticks inside the text, so an Answer containing "`````" and a fake "## Item" heading stays inside its fence.

### 4. A rating belongs to the exact text the person read

A grade is only meaningful for the text it was given for. This block shows how a grade could silently drift away from its text.

**The situation.** Monday: you grade item `237800f55a9e` as faithfulness `full`. Tuesday: the runner is fixed and the same case now gets different Evidence. The Answer text happens to be identical.

| Moment | Your ratings file | The Answer to calibrate | The first version did |
|---|---|---|---|
| Monday | `faithfulness: full`, Answer hash A | Answer A, Evidence E1 | — |
| Tuesday | unchanged | Answer A, Evidence E2 | Answer hash still A: counted Monday's grade |
| Report | — | — | "you and the judge agree", about different Evidence |

**The hidden basic fact.** Faithfulness asks "is every statement backed by the Evidence the Answer was given?". Change the Evidence and the right grade can change, even when the Answer did not. The same holds for the claims (completeness) and the Question (correctness).

**The fix.** Each rated item stores `shown_sha256`: the SHA-256 of the whole text the rater was shown, the judge's own payload. The ratings file also stores the rubric version and fingerprint. `calibrate` raises `StaleRating` when any of them differs. The judge's side is bound by its Answer hash, which is what `JudgeRun` gives; the judge's run file already refuses a changed Question, claim, or Evidence through its plan hash.

```python
# Was: bound only to the Answer and the number of claims.
if rated.answer_sha256 != answer_sha256 or rated.claims != claims: ...

# Became: bound to everything the rater was shown.
if rated.shown_sha256 != item.shown_sha256 or rated.claims != item.claims:
    raise StaleRating(f"rater {name}: item {key} was rated for other text")
```

This is also how **rubric changes** work. If a disagreement shows that a rubric word is ambiguous, you change the words in `RUBRIC`, which forces a new `RUBRIC_VERSION` (M10-T07's pinned hash test). Every old rating file then raises `StaleRating`, and people grade again under the new words. Old and new grades never mix.

### 5. Why raw agreement is not enough: kappa

Raw agreement rewards a lazy judge. This block works through the example from "What you will do".

**The situation.** Thirty answerable items. You: `partial` on 10, `full` on 20. Judge: `full` on all 30.

**The numbers, step by step.**

| Quantity | How it is computed | Value |
|---|---|---|
| Raw agreement | same value on 20 of 30 units | 20/30 = 0.667 |
| Your mix | full 20/30, partial 10/30 | |
| Judge's mix | full 30/30 | |
| Chance agreement | both say full by luck: (20/30)·(30/30); both say partial: (10/30)·(0/30) | 0.667 |
| Kappa | (raw − chance) / (1 − chance) = (0.667 − 0.667) / 0.333 | 0 |
| Mean difference | judge − you, averaged: 10 units at +1, 20 at 0 | +0.333 |

**The hidden basic fact.** When most Answers are good, saying `full` to everything already agrees most of the time. Kappa asks how much better than that the judge does.

**Two edge cases the code handles.** When both raters give one single value to everything, chance agreement is 1 and kappa would divide by zero. The code reports None (shown as `n/a`), never 0, because "no information" is not "no agreement". When nothing was compared at all, every number is None.

**How bad it is with 30 to 50 items.** Kappa on so few units moves a lot from one sample to another. The report always shows `compared` next to kappa, and a small difference between two pairs is not a finding.

### 6. Not rated is not agreement

A person may leave a grade as `todo`; a judge reply may be `Missing` (M10-T07). This block shows why they are skipped, and counted.

**The situation.** You leave claim 0 of one item as `todo`. The judge failed on another item, so its three units are `Missing.JUDGE_FAILED`.

**What goes wrong if a gap counts as a value.** Treating `todo` as 0 makes you look strict and invents a disagreement. Dropping it silently hides that the judge fails on exactly the hard items.

**The fix.** A unit that either rater left without a value is left out of that pair's numbers and added to `skipped`. The report's Progress table shows, for every rater and for the judge, how many units have a value and how many do not.

### 7. Remaining bias: slices and the sign of the difference

The task asks for remaining bias. This block shows where the report makes it visible.

**The situation.** The judge agrees with you well on English questions and is half a level more lenient on Ukrainian ones. The total hides it.

**The fix.** Every pair gets numbers for four slices: `all`, `question-en`, `question-uk`, and `cross-language` (an answerable case whose evidence is in the other language). The mean difference has a sign: the second rater minus the first, and the judge is always second. A positive value on `question-uk` only is a language bias. Other biases you write up yourself from the disagreement list: you recognising cases from M10-T05 (block 3), or the judge rewarding long answers.

### 8. The report: numbers and case IDs only

The report is the evidence you will commit. This block shows what may be in it.

**The situation.** The corpus is your private Confluence export. A report that quoted a Question or a claim would put private text into the public repository.

**The fix.** `report` writes three tables: progress, agreement per pair, dimension, and slice, and every disagreement with case ID, dimension, claim number, spread, and each rater's value. It never reads a text, and it never reads a rater's note. A test plants a marker in every text and every note and checks it never reaches the report. Errors follow the same rule.

### 9. A person's ratings are never overwritten

Grading 40 Answers takes an evening. This block shows how the first version could lose that evening.

**The situation.** The first version wrote each file to a fixed temporary name, `<rater>.json.partial`, then moved it into place.

| Moment | What exists | First version |
|---|---|---|
| 1 | `reviewer-one.json.partial` is a link to `reviewer-two.json` (planted, or left by a crash) | — |
| 2 | `write_sheet(folder, "reviewer-one", ...)` | opened the fixed name, followed the link, and emptied `reviewer-two.json` |
| 3 | — | reviewer two's grades are gone |

**The hidden basic fact.** Opening a path for writing follows a symbolic link to wherever it points. A fixed name is a name someone else can occupy first.

**The fix.** Each file is first written to a fresh temporary file from `tempfile.mkstemp`: a unique random name, created only if nothing has that name, readable by its owner only (mode 0600). Then:

- the ratings file is created with `os.link`, which fails if the name exists, even as a dangling link, so ratings made meanwhile are never overwritten;
- the sheet is replaced with a rename, which replaces the name itself, never a file it links to;
- if that rename fails, the ratings file just created is removed again, so the rater is not left with a ratings file and no sheet (every rerun would otherwise stop at `SheetExists`);
- a `finally` removes the temporary files whatever happens.

```text
mkstemp     -> .calibration-k3j9.partial   (new, 0600, nobody else's)
os.link     -> reviewer-one.json           (fails with FileExistsError if it exists)
rename      -> reviewer-one.md             (replaces the name, not a link's target)
              if it fails: remove reviewer-one.json again, report "the sheet cannot be written"
unlink      -> temporary names removed
```

One everyday analogy: you write your letter on a fresh sheet from a sealed pad, and only then put it in a mailbox that refuses a second letter.

### 10. The invariant, the expected failure, and the owners

- **Invariant.** Every number in a calibration compares two grades given to the same text under the same rubric, and every unit without a grade is counted as skipped, never as a value.
- **Expected failure.** A rating made for other text or another rubric (`StaleRating`); ratings that do not pair up with the picked items (`CalibrationMismatch`); a broken or hostile ratings file or object (`InvalidRatings`); an existing ratings file (`SheetExists`). Every error names case IDs, item keys, rater names, or counts.
- **Retries.** None. The module makes no call, so there is nothing to retry. A failed write leaves no file behind; running again is the retry.
- **Authorization.** The module does not decide who may see a text. The organiser does, by giving each rater only their own two files, and keeping the secret. Files are created readable by their owner only.

## Step 1 — Read and predict

**No coding in this step.**

Before writing code, look at the pieces this module reuses, and write down what you expect to fail.

1. Open `src/knowledge_service/evaluation_judge.py` and find `JudgeInput`, `build_request`, `JudgeRequest.payload`, and `JudgeRun`. Calibration takes the same `JudgeInput` list the judge took, and the `JudgeRun` the judge returned.
2. Open `src/knowledge_service/evaluation_answer_rubrics.py` and find `RUBRIC`, `Level`, `Missing`, `AnswerJudgment`, and `score_answer`. The sheet prints `RUBRIC`'s words; `score_answer` checks the judge's judgment.
3. Print one released case's ID to see the label leak from block 3:

```bash
python3 -c "import json; print([c['id'] for c in json.load(open('datasets/private/evaluation/public-corpus-cases-v1.json'))['cases']])"
```

**Check.** Write two sentences in your work log: the invariant from block 10 in your own words, and the one failure you expect to see first when you run the tests before the code is complete.

## Step 2 — Start the module: rules, errors, and result types

**Coding step.**

**In plain words.** This first part of the new file says what the module promises, sets its limits (30 to 50 items, at most 5 raters), and defines its error types and the shapes of its results: one rater's grades, an agreement between two raters, one disagreement, and the whole calibration. It ends with the function that gives each item its secret name.

| Piece | What it holds or does |
|---|---|
| Module docstring | The four moves and every guarantee from the blocks above |
| `MIN_ITEMS`, `MAX_ITEMS`, `MAX_RATERS` | 30, 50, 5 |
| `MIN_SECRET_BYTES` | A secret of at least 16 bytes, so it cannot be guessed |
| `JUDGE`, `TODO` | The judge's name in the numbers; the word for "not graded yet" |
| `SLICES` | `all`, `question-en`, `question-uk`, `cross-language` |
| Errors | `CalibrationError` and four subclasses, all `ValueError` |
| `RatedItem`, `Ratings` | One person's grades, as read back from their file |
| `Progress`, `Agreement`, `Disagreement`, `Calibration` | The results |
| `item_key` | The HMAC name of one item for one rater (block 3) |

Create `src/knowledge_service/evaluation_calibration.py` with:

```python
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
```

`RatedItem` uses None for two different meanings, and the number of claims tells them apart: with claims, None means `todo`; with no claims, correctness and completeness do not apply.

**Check.** `uv run python -c "import knowledge_service.evaluation_calibration"` prints nothing. Do not call `item_key` yet: it uses `_check_secret`, which Step 8 adds.

## Step 3 — Pick 30 to 50 Answers

**Coding step.**

**In plain words.** This part picks the Answers people will grade. It puts them in groups by language and answerability, shuffles each group with the seed, and takes one from each group in turn until it has enough (block 2). It also defines the small record the rest of the module keeps for each checked Answer.

- `_Item` holds one checked Answer with what calibration reads from it: its case ID, its number of claims, the fingerprint of what a rater is shown, the Answer's fingerprint, its group, and its slices.
- `pick_items` checks `count` and `seed`, checks every input with the judge's own rules (Step 7 writes `_checked_inputs`), then takes turns over the groups.

Append:

```python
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
```

**Check.** Nothing runs yet: `_checked_inputs` arrives in Step 7. Pyright reports it as undefined until then; that is expected.

## Step 4 — Write the blinded sheet

**Coding step.**

**In plain words.** This part writes the two files a rater gets: a ratings file with every grade set to `todo`, and a readable sheet with the rubric and every Answer exactly as the judge saw it. Items are named by their secret key and sorted by it. If the rater already has a ratings file, nothing is written.

| Function | What it does |
|---|---|
| `write_sheet` | Checks the secret, the rater name, and the items; builds the `todo` document; makes the folder; writes both files with `_write_new_pair` (Step 8) |
| `worksheet` | The Markdown: instructions, the rubric's words for each dimension, then each item's Question, Answer, claims, and Evidence in fenced blocks |

Append:

```python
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
```

The ratings file stores `shown_sha256` and `claims` for every item. Those two values are what block 4's binding check compares later.

**Check.** Wait for Step 8; the files cannot be written before `_write_new_pair` exists.

## Step 5 — Read a rater's file back

**Coding step.**

**In plain words.** This part reads a ratings file after a person has edited it. It accepts only the rubric's words and `todo`, checks that every item has the right shape for its number of claims, and turns the words into levels. A broken file is refused with an error that names the field, never the file's text.

- `_ItemFile` and `_RatingsFile` are strict Pydantic models: no unknown key, no type conversion, limited lengths. `Literal` lists the allowed words.
- `load_ratings` reads the file (Step 8's `_read_bytes` and `_parse`), then checks what a model cannot: the same item twice, correctness given to an item with no claims, or the wrong number of completeness words.

Append:

```python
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
```

`_COVERED.get(word)` turns `"todo"` into None, and `_level` does the same for levels. A `todo` therefore becomes "no value", which block 6 skips and counts.

**Check.** Wait for Step 8.

## Step 6 — Calibrate and report

**Coding step.**

**In plain words.** This is the heart of the module. It lines up every unit of every item, takes each rater's grade and the judge's grade for it, and refuses any grade made for other text. Then it compares every pair, for every dimension and every slice, and lists every unit where someone disagrees. The report prints all of it as tables with numbers and case IDs only.

| Part of `calibrate` | What it does |
|---|---|
| Checks | The secret, the items (Step 7), the ratings (Step 7), the judge's maps (Step 7) |
| Pairing | Every rater must have exactly one grade per picked item: missing or extra keys raise `CalibrationMismatch` |
| Binding | A grade whose `shown_sha256` or claim count differs raises `StaleRating` (block 4) |
| Values | One `int` or None per unit, for every rater and for the judge |
| Pairs | Every two raters, then every rater with the judge (the judge is always second) |
| Results | `_agreement` per pair, dimension, and slice; `Progress` per rater; `_disagreements` |

Append:

```python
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
```

**Check.** Wait for Step 8.

## Step 7 — Check what callers hand over

**Coding step.**

**In plain words.** These functions stand at the module's door. They check every Answer with the judge's own rules, copy every rater's grades into plain dictionaries while checking each value's type, and copy the judge's results the same way. Hostile or broken objects become one of the module's own errors, never a crash with a raw Python error.

| Function | Guards against |
|---|---|
| `_checked_inputs`, `_checked_input` | An input the judge would refuse, a deleted field, a case ID or label swapped after loading, the same case twice |
| `_checked_ratings` | A wrong type, a deleted field, the same rater twice, another rubric |
| `_copied_items` | A mapping whose methods raise or whose pairs are not pairs, keys that are not text |
| `_checked_rated` | A wrong type, a hash that is not a SHA-256, `claims` given as `2.0`, a text that claims to equal anything |
| `_judge_maps` | A deleted field, maps that are not dicts, keys that are not text |
| `_units`, `_rated_values`, `_judged_values` | Turn grades into one value per unit; the judge's `Missing` becomes None |

Why check the case ID again, when the dataset loader already did? Case IDs are printed in errors and in the report. A field swapped after loading could put text there, which breaks the "numbers and IDs only" rule.

Why check `type(x) is str` before comparing? A subclass of `str` can redefine `!=` to always say "equal". The adversarial review used exactly that to slip a stale grade past the binding check.

Append:

```python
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
```

**Check.** Wait for Step 8.

## Step 8 — Numbers, small helpers, and files

**Coding step.**

**In plain words.** The last part computes agreement and kappa exactly as block 5 shows, finds the disagreements, and contains the small helpers: checking names and the secret, printing numbers, fencing text. It ends with the file code: reading a file safely, parsing it strictly, and writing new files without ever overwriting a person's ratings (block 9).

| Function | What it does |
|---|---|
| `_agreement` | Raw agreement, chance agreement, kappa (None when chance is 1), mean difference; all `Fraction` |
| `_disagreements` | Every unit with two different values, biggest spread first |
| `_fenced` | A fence longer than any backtick run; splits on `"\n"` only, so every line, blank ones too, stays as the judge read it |
| `_read_bytes` | Opens without blocking, accepts a regular file only, reads at most the limit |
| `_parse` | UTF-8 with or without a byte-order mark, no `NaN`, no repeated key, then the strict model; errors name fields only |
| `_write_new_pair` | Block 9's temporary file, link, rename, and removal of the ratings file when the sheet fails |

Append:

```python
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
```

Then append the rest of the file:

```python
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
```

**Check.**

```bash
.venv/bin/ruff format src/knowledge_service/evaluation_calibration.py
.venv/bin/ruff check src/knowledge_service/evaluation_calibration.py
.venv/bin/pyright src/knowledge_service/evaluation_calibration.py
```

All three are clean: `0 errors, 0 warnings, 0 informations` from Pyright.

## Step 9 — Test the module

**Coding step.**

**In plain words.** The tests build 30 to 51 test Answers in English and Ukrainian, some cross-language and some unanswerable, plant marker words in every text and label, and check each promise of the module: the sheet hides labels, keys need the secret, files are private and never overwritten, broken files are refused quietly, the numbers match block 5, stale grades are refused, and the report holds no text. The last tests are the regressions from the adversarial review.

Create `tests/test_evaluation_calibration.py` in parts.

### Part 1: the fixture

`TEXT` is planted in every text a rater may read; `LABEL` in every case ID and label a rater must not see; `NOTE` in rater notes. `some_items` makes Answers in every group; `a_run` makes a `JudgeRun` that says `full` to everything unless told otherwise; `ratings_of` makes a rater who also says `full` unless told otherwise.

```python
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
```

### Part 2: keys and picking

```python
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
```

### Part 3: the sheet

```````python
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
```````

### Part 4: reading ratings back

```python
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
```

### Part 5: agreement

The first test is block 5's example, number for number.

```python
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
```

### Part 6: binding and pairing

```python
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
```

### Part 7: the report and the property test

The property test lets Hypothesis invent any mix of grades, gaps, and judge failures, and checks that every number stays in its range and the report never holds text.

```python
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
```

### Part 8: the adversarial review's regressions

Each test here failed against the first version of the module, or fails when its fix is undone (Step 11).

````python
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
````

**Check.**

```bash
uv run pytest tests/test_evaluation_calibration.py -q
```

Expected: `67 passed`.

## Step 10 — Document the calibration

**No coding in this step.**

Update `docs/evaluation.md` in three places.

1. In "Human verification", replace the last sentence "The calibration of 30–50 cases by a second bilingual reviewer is not built yet." with:

```text
Calibrating the judge against blinded human ratings is described in "Judge calibration".
```

2. At the end of "Answer judge", replace "until it is calibrated against blinded human ratings (M10-T10), its agreement with people is unknown." with:

```text
its agreement with people is measured by "Judge calibration" below.
```

3. After that paragraph, before "## Judge policy", add:

```markdown
### Judge calibration

`knowledge_service.evaluation_calibration` measures how often the judge agrees with people, and people with each other, on the same 30 to 50 Answers.

1. **Pick.** `pick_items` chooses the Answers with a fixed seed, taking turns over question language, evidence language, and answerability.
2. **Sheet.** `write_sheet` gives each rater `<rater>.json`, with every value set to `todo`, and `<rater>.md`, which shows each Answer as the judge read it: the Question, the Answer, the numbered expected claims, and the numbered Evidence texts. It shows no case ID, label, judge level, or other rater's value. Items are named by a key made with a secret the organiser keeps, so a key names no case. Both files are mode 0600 and belong in the Git-ignored `datasets/private/calibration/`. An existing ratings file is never overwritten.
3. **Rate.** The rater replaces each `todo` with a word of the rubric: correctness, one coverage per expected claim, and faithfulness; an item with no claims gets faithfulness only.
4. **Calibrate.** `calibrate` pairs every rater with every other rater and with the judge. For each dimension and for the slices `all`, `question-en`, `question-uk`, and `cross-language`, it reports the units compared and skipped, raw agreement, Cohen's kappa, and the mean difference in levels (the second rater minus the first; above 0 means the second is more lenient). `report` turns this into Markdown with every disagreement, naming case IDs and numbers only.

Rules a caller can rely on:

- A rating is bound to the SHA-256 of everything its rater was shown and to the rubric version and fingerprint. A changed Question, Answer, claim, Evidence text, or rubric raises `StaleRating`. A rubric change therefore needs a new `RUBRIC_VERSION` and new ratings.
- A judgment is bound to the SHA-256 of its Answer. The judge's run file binds the rest of its plan.
- A `todo` value or a judge's `Missing` is skipped and counted, never treated as agreement. A number that cannot be computed is None (`n/a`), never 0. Kappa is None when chance alone predicts full agreement, as when everyone gives one value.
- Errors and the report hold case IDs, item keys, rater names, and numbers, never text or a rater's note.

Kappa on 30 to 50 Answers is noisy: read it with its `compared` count, and do not treat a small difference between two pairs' kappas as a finding. The calibration commands, and a calibration on real Answers, come after the evaluation runner (M10-T11) produces Answers; the second bilingual reviewer's ratings are still to be collected.
```

**Check.** `make docs-check` passes.

## Step 11 — Run the checks, break the code on purpose, record the evidence

**Coding step** only if a check fails; otherwise no new code.

1. Run every gate:

```bash
make format-check
make lint
make typecheck
make test-unit
make docs-check
git diff --check
make hooks
```

2. Break the code on purpose, one change at a time, run the named test, and confirm it fails. Then undo the change. Turn off bytecode while you do this (`PYTHONDONTWRITEBYTECODE=1`), so a same-size edit made within one second cannot reuse an old compiled file.

| Change in `evaluation_calibration.py` | Test that must fail |
|---|---|
| `partials[1].replace(sheet)` → `sheet.write_text(text, encoding="utf-8")` | `test_a_planted_link_never_redirects_a_write` |
| `os.link(partials[0], ratings, follow_symlinks=False)` → `partials[0].replace(ratings)` | `test_a_sheet_never_overwrites_ratings` |
| Binding check: drop `rated.shown_sha256 != item.shown_sha256 or` | `test_a_rating_for_other_shown_text_is_stale` (4 cases) |
| `hmac.new(secret, message, hashlib.sha256)` → `hashlib.sha256(message)` | `test_an_item_key_needs_the_secret_and_differs_per_rater` |
| Drop the `type(rated) is not RatedItem` check | `test_hostile_ratings_raise_typed_errors` |
| Drop `type(shown) is not str or` | `test_hostile_ratings_raise_typed_errors` |
| Drop `type(judged_answer) is not str or` | `test_a_hostile_judge_run_or_input_raises_typed_errors` |
| Drop the `isinstance(path, Path)` check in `load_ratings` | `test_a_hostile_judge_run_or_input_raises_typed_errors` |
| `text.split("\n")` → `text.splitlines()` in `_fenced` | `test_a_sheet_keeps_every_line_as_the_judge_read_it` |
| Drop `object_pairs_hook=_unique_keys,` | `test_load_refuses_a_repeated_key_and_accepts_a_byte_order_mark` |
| `"utf-8-sig"` → `"utf-8"` | `test_load_refuses_a_repeated_key_and_accepts_a_byte_order_mark` |
| `kappa = None if chance == 1 else ...` → `kappa = observed` | `test_a_judge_that_always_says_full_agrees_often_but_kappa_is_zero` |
| Count a skipped unit as `(a or 0, b or 0)` instead of `skipped += 1` | `test_unrated_and_missing_units_are_skipped_and_counted` |
| `_fenced(item.case.question)` → `_fenced(item.case.case_id + item.case.question)` | `test_a_sheet_is_blinded_private_and_all_todo` |
| Replace `if ratings.lstat().st_ino == linked: ratings.unlink()` with `pass` | `test_a_failed_sheet_leaves_no_ratings_file` |
| Unpack the pairs outside the `try`: `pairs = list(cast(Mapping[object, object], items).items())` | `test_a_proxy_over_bad_pairs_raises_a_typed_error` |
| Case ID check: `if type(case_id) is not str or not _NAME.fullmatch(case_id):` → `if False:` | `test_a_case_changed_after_loading_raises_a_typed_error` (2 cases) |
| Label check: `type(cast(object, case.question_language)) is not Language` → `False` | `test_a_case_changed_after_loading_raises_a_typed_error` |

3. Make a calibration report on test data, to see what the real one will look like. This prints the report for 30 test Answers, where you give `partial` to ten and the judge says `full`:

```bash
PYTHONPATH=src:tests .venv/bin/python -c "
from test_evaluation_calibration import *
items = [an_item(n) for n in range(30)]
over = {i.case.case_id: rated(i, correctness=Level.PARTIAL) for i in items[:10]}
print(report(run_calibration(items, [ratings_of('reviewer-one', items, over)], a_run(items))))
" | head -30
```

Look for the row `| reviewer-one | judge | correctness | all | 30 | 0 | 0.667 | 0.000 | 0.333 |`.

4. Write `docs/evidence/M10-T10-calibrate-judge-against-humans.md`. Include: the gate results, the deliberate-break table with "caught" for each row, the test-data report's agreement row above, and a section "Deferred" that says plainly:

```text
Deferred: the real calibration needs Answers from M10-T11 and a second bilingual
reviewer. After M10-T11: pick 30-50 Answers from the private Confluence run with
pick_items, write one sheet per rater into datasets/private/calibration/ with a
secret kept outside that folder, collect both raters' files, run calibrate, and
commit only the report's numbers and case IDs. Record there: every disagreement
read and explained, any rubric change (new RUBRIC_VERSION, ratings redone), and
the remaining bias (language slices, reviewer one knew the cases from M10-T05).
```

**Check.** Every gate passes, every row of the break table is caught, and the evidence file names no Question, Answer, claim, or Evidence text.

## Completion checklist

- [ ] `src/knowledge_service/evaluation_calibration.py` exists, and format, lint, and Pyright are clean.
- [ ] `tests/test_evaluation_calibration.py` passes: 67 tests.
- [ ] The sheet shows only the Question, the Answer, the claims, and the Evidence; keys need the secret.
- [ ] A changed Question, Answer, claim, Evidence, or rubric raises `StaleRating`.
- [ ] Block 5's example gives agreement 0.667, kappa 0, mean difference +0.333.
- [ ] An existing ratings file is never overwritten, and a planted link redirects nothing.
- [ ] `docs/evaluation.md` has the "Judge calibration" section, and `make docs-check` passes.
- [ ] Every gate passes, and all 18 deliberate breaks are caught.
- [ ] The evidence file records the results and the "Deferred" section.
- [ ] You answered the reflection questions in your own words.

When you are done, share your implementation or any error, and I will review it.

## Reflection questions

1. Suppose you finish grading on Monday, and on Tuesday the system gets a new prompt and gives a different Answer to one case. What does `calibrate` do with your Monday grade for that case, and why is that better than using it?
2. The judge says `full` to every Answer, and 80% of the Answers really are full. Its raw agreement with you is high. What does kappa say about this judge, and what does that tell you about trusting raw agreement?
3. You stop halfway and leave 15 grades as `todo`. How do those 15 units appear in the report, and why would counting them as `none` give a wrong picture of the judge?
4. Why does the item key need a secret? Describe what someone could do with only the case IDs if the key were a plain hash.
5. You are reviewer one and you checked these cases yourself in M10-T05. How could that make your grades agree with the judge more, or less, than a stranger's would? Where in the report would you mention it?
6. What result from a real calibration would show that this design is wrong? For example: two people disagree with each other as much as each disagrees with the judge. What would you change first then: the judge, the rubric, or the way items are picked?
