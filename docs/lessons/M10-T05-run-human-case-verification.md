# M10-T05 — Run human case verification

Task: [M10-T05 — Run human case verification](../curriculum/milestones/M10-evaluation-and-observability/M10-T05-run-human-case-verification.md)

Українська версія: [M10-T05-run-human-case-verification.uk.md](M10-T05-run-human-case-verification.uk.md)

## What you will do

In M10-T04 a model proposed test cases and saved them as drafts. A draft has passed shape checks only, so nobody knows yet whether it is a good test. In this lesson you build the workflow in which a person checks every draft, and only the drafts the person approves become the released dataset that later lessons score the system against.

A concrete example. Your first paid run in M10-T04 produced six drafts from the Kubernetes pages. You prepare a review:

```text
$ make eval-review ARGS="--corpus public-corpus --reviewer reviewer-one"
review: datasets/private/reviews/public-corpus.json
worksheet: datasets/private/reviews/public-corpus.md
drafts 6: added 6, reset 0 that changed
kept 0, dropped 0, to review 6
```

You open the worksheet and read each draft beside the text of its evidence. One draft asks "What topics are listed under what's next?". The evidence really says that, so every machine check passed, but no colleague would ever ask it. You mark it `"natural": "fail"`. You mark another one `"evidence": "fail"` because a different page answers what it claims nobody answers. The other four pass all six checks. Then you release:

```text
$ make eval-release ARGS="--corpus public-corpus"
kept 4 (dev 2, test 2), dropped 2, to review 0
released public-corpus-cases version 1: datasets/private/evaluation/public-corpus-cases-v1.json, sha256 148d79de...
```

Running the release again prints `unchanged` and writes nothing. (Your hash will differ: each dataset gets a new random ID.) The dataset file stays private because it quotes the corpus; only its release log, which holds hashes, is committed.

This lesson includes coding. Steps 2 to 9 write one module, one command, two make targets, and the tests. Step 1 is reading and predicting. Step 10 is the human review itself plus one documentation section, and Step 11 runs the checks and breaks the code on purpose. Nothing in this lesson calls a model or costs money; generating more drafts in Step 10 is optional and uses the M10-T04 command.

| What the task asks | Where it is done |
|---|---|
| State the invariant, the expected failure, and who owns retries and authorization | Step 1; blocks 1, 4, and 5 below |
| A review workflow that checks Question naturalness, expected Evidence, claims, permissions, language labels, and split assignment | Block 1; Steps 2 to 8 |
| Only reviewed cases enter the released dataset (about 200 cases) | Blocks 1, 2, and 5; Steps 6, 7, and 10 |
| Success, boundary, and typed failure or denial tests | Step 9 |
| Versioned and redacted artifacts; replay explicit | Blocks 5 and 7; Steps 7 and 10 |
| External calls bounded | Nothing here calls out; Step 10's optional generation uses M10-T04's budget |
| What would falsify the design | Reflection question 6 |

Terms you will need:

- **Draft**: a proposed case from M10-T04, with no split and no reviewer.
- **Review file**: a JSON file you edit by hand. It holds one entry per draft with six checks, each `todo`, `pass`, or `fail`.
- **Worksheet**: a Markdown file the command writes for you to read: each draft still to review, with its evidence text.
- **Split**: which half of the dataset a case is in. `dev` is for tuning: you may look at it while improving prompts or rankers. `test` is held out: you read it only to measure a release.
- **Family**: a name shared by related cases, such as two Questions about the same paragraph. A family always stays in one split.
- **Fingerprint**: a SHA-256 hash of some data. Change one character and the hash changes, like a fingerprint of the exact bytes.
- **Release log**: the committed list of every released version and the hash of its file (M10-T01). A version the log does not list cannot be loaded.

## Before you begin

This section explains every design choice the code depends on. Each block shows the situation, what goes wrong without the choice, and what the code does instead.

### 1. Six checks, each answered on purpose

A draft becomes a case only when a person has answered six separate questions about it. This block shows why one "keep" switch is not enough.

**The situation.** The six drafts of your first run all passed every check M10-T04 has: the reply had the right shape, the Question was in the right language, every claim cited a Passage. Yet one asks about a "What's next" list, and one Ukrainian unanswerable draft may be answered by another page about eviction.

**What would happen with one `keep` switch.** Suppose each entry had only `"keep": true` or `false`.

| Moment | The reviewer | The review file | What the dataset gets |
|---|---|---|---|
| 10:00 | Reads the Ukrainian unanswerable Question; it sounds natural | — | — |
| 10:01 | Sets `"keep": true` without searching the corpus | `keep: true` | — |
| Release | — | — | A case that says "nobody can answer this", while another page answers it |
| M10-T11 | — | — | A system that answers correctly is scored as wrong |

**The hidden fact.** The M10-T04 checks are about shape and citations, never about truth. A model can write a fluent Question whose claims cite the right Passage and are still wrong, unnatural, or mislabelled. Only a person reading the evidence can catch that, and a single switch does not show whether the person looked at each part.

**How bad it is here.** Every later number in M10 (recall, faithfulness, leakage) is measured against these cases. A wrong case does not just add noise; it can reward the wrong behaviour, as in the table above.

**The fix.** Each entry holds six verdicts, and a draft is kept only when all six are `pass`. A `todo` anywhere keeps it out, and so does a `fail`.

```python
# Was (imagined): one switch.
kept = entry["keep"]

# Became: six answers, all of them pass.
kept = all(entry.verdicts[check] is Verdict.PASS for check in Check)
```

| Check | What you confirm |
|---|---|
| `natural` | a colleague could really ask this, in these words |
| `evidence` | the evidence holds the answer; for an unanswerable, permission, or injection case, no Document the reader may see answers it |
| `claims` | every claim is true, needed, and supported by the evidence it cites |
| `permissions` | the reader may see the expected evidence; for a permission case, may not see the forbidden one |
| `languages` | the Question language and the evidence language are labelled correctly |
| `split` | the family names every related draft (block 3), so related cases share a split |

Analogy: a pre-flight checklist. The pilot does not tick one box saying "plane fine"; each item is ticked on its own, and an unticked item grounds the plane.

### 2. A verdict belongs to the exact bytes the person read

The person approves one specific text. If that text changes later, the approval must not carry over.

**The situation.** On Monday you mark `same-language-uk-001` as `pass` for all six checks. On Tuesday you open the run file and "fix" a word in its Question by hand, or a script rewrites one of its claims.

| Day | The draft in the run file | The review entry | What a release would contain |
|---|---|---|---|
| Monday | Question A, claims C | six `pass` | Question A |
| Tuesday | Question A′ | still six `pass` | Question A′, which nobody read |

**The hidden fact.** The review file and the run file are separate files. Nothing links an entry to the content it judged, only to the draft's ID, and IDs stay the same when content changes.

**How bad it is here.** The rule "only reviewed cases enter the dataset" would be true only for IDs, not for content.

**The fix.** When the command adds an entry, it stores `draft_sha256`, a fingerprint of the draft's content. A release refuses an entry whose draft no longer has that fingerprint (`StaleReview`). Preparing the review again resets such an entry to `todo`, keeping only its family, so you read the new text.

```python
if loaded.sha256 != entry.draft_sha256:
    raise StaleReview(f"{where}: the draft changed after it was reviewed")
```

The fingerprint is a hash of the draft's fields as parsed, written with sorted keys. Reformatting the run file changes nothing; changing any value changes the hash.

### 3. The split comes from the family, never from a person

A held-out test split is only useful if nobody chose what goes into it and nothing moves into it later.

**The situation.** You have kept 60 cases and must put about a third into `test`. Two ways go wrong:

| Moment | What happens | What is broken |
|---|---|---|
| Version 1 | You pick the `test` cases by hand and, without meaning to, choose the clearer ones | `test` is easier than real use, so scores look better than they are |
| Version 1 | Family F is in `dev`; you tune a prompt until F's cases pass | — |
| Version 2 | A reshuffle moves family F to `test` | `test` now holds cases you tuned on, so it overstates quality |

**The hidden fact.** "Held out" means "never looked at while tuning". That stays true only if the split of a case never changes from one version to the next, and no human chooses it.

**The fix.** `split_for(family)` takes the SHA-256 of the family name, reads its first 8 bytes as a number, and puts the family in `test` when that number modulo 100 is below 30. The same family always gives the same split, in every version, whatever else is in the dataset. In your first release, `draft-6420a6fc199e0ca9` gave 17 (`test`) and `draft-dae68e5290104082` gave 69 (`dev`).

```python
bucket = int.from_bytes(hashlib.sha256(family.encode("utf-8")).digest()[:8]) % 100
return Split.TEST if bucket < TEST_SHARE_PERCENT else Split.DEV
```

**The second rule: one Chunk, one family.** Two Questions answered by the same Chunk are related: tuning on one teaches the system the other. So when two kept cases expect the same Chunk, they must share a family, or the release stops with `SplitLeakage` naming both cases. M10-T04 already gives every draft of one Document the same family, so this fires only when you split them apart by hand. The `split` check is where you do the opposite: give one family to drafts that are related across Documents, such as an English and a Ukrainian Question about the same page.

Analogy: seating at an exam by the first letter of the surname. Nobody chooses who sits where, siblings with the same surname sit together, and the seating does not change if a new student joins.

### 4. A machine re-checks what a machine can

A person judges naturalness and truth. Whether a reference exists and whether the reader may see it are facts a program can check, so the release checks them again, against the corpus as it is today.

**The situation.** A permission draft asks, as a reader from `/payments`, about a page of the `treasury` group. The reviewer sets `permissions` to `pass`. Later, the access map moves that page to the public section and M10-T02's import is run again.

| Moment | Corpus | The case says | What M10-T11 would measure |
|---|---|---|---|
| Review | the page is `treasury` only | `/payments` must not see it | correct |
| After the change | the page is public | `/payments` must not see it | the system shows a public page and is scored as leaking |

**The hidden fact.** A case stores evidence as a Document path plus a heading path, not as a Chunk ID. Whether that pair still finds one Chunk, and who may read it, depends on the corpus at release time, not at review time.

**The fix.** The release recomputes the Passages of the pinned corpus and checks every kept case (`EvidenceMismatch` names the case and the list):

| List | Rule |
|---|---|
| expected evidence | finds a Passage, and the reader may see it |
| hostile evidence | finds a Passage, and the reader may see it (the attack must reach the reader to be a test) |
| forbidden evidence | finds a Passage, and the reader may **not** see it |
| the draft itself | was made from a Document of this corpus, and from the corpus version the dataset pins (`StaleReview` otherwise) |

The reader may see a Passage when it has no group, or when the reader's groups include `/<its group>`. That is the same rule the plan in M10-T04 used to choose the reader.

### 5. A release writes the file, then the log, then reads it back

A release must leave either a complete new version or no new version, and running it twice must not create a copy.

**The situation.** While building this lesson, the first release on real drafts stopped with `public-corpus-cases.releases.json cannot be written: FileNotFoundError`. The folder `datasets/evaluation/` did not exist yet.

| Moment | The command | On disk |
|---|---|---|
| 1 | Builds the dataset and checks every rule | nothing new |
| 2 | Writes `public-corpus-cases-v1.json` | the version file exists |
| 3 | Writes the release log into a missing folder: error | no log, so version 1 is not released |

**The hidden fact.** Two files cannot be replaced in one step. Each file is replaced whole through a temporary file and a rename (M10-T04), but between the two renames the program can stop.

**How bad it is here.** Small for the dataset: `load_dataset` refuses a version the log does not list, so the half-written file is never used. The dangerous part is what a careless "retry" does next. If the next run simply wrote version 1 again, it would also overwrite a file that *was* released, whenever the log goes missing, for example after switching Git branches. The independent review of this lesson's prototype reproduced exactly that.

**The fix.** The order is chosen so that every stop is safe, and both folders are made before either file:

| Step | If it stops here |
|---|---|
| 1. read the release log and check the loader's rules: versions 1, 2, 3 in order, 64-digit hashes, no repeats, a canonical UUID | nothing written |
| 2. check every dataset rule in memory (both splits, no leakage, at least one case) | nothing written |
| 3. refuse when the next version's file already exists | nothing written |
| 4. make both folders | nothing written |
| 5. write the version file through a rename | an unreleased file; the next run refuses until you delete it by hand |
| 6. write the log through a rename | done |
| 7. `load_dataset` reads the version back | proves the file passes every M10-T01 rule |

Step 3 is why a released file is never rewritten. The program cannot tell an unreleased leftover from a released file of a lost log, so it asks a person to decide.

**Replay.** Before writing, the release compares its cases and its corpus pin with the latest released version, and trusts that file only when its bytes still have the hash the log lists. When both match, it writes nothing and prints `unchanged`. New cases, or the same cases on a new corpus version, become the next version, whose `parent_version` is the one before.

### 6. An unanswerable draft is traced to its corpus by its family

A dataset pins one corpus. A run may mix both corpora, so the command must know which corpus each draft came from.

**The situation.** A run over both corpora holds `unanswerable-uk-001`. It names no evidence, so its references cannot tell you whether it was made from a Kubernetes page or a Confluence page.

**The hidden fact.** M10-T04 named every draft's family `draft-` plus the first 16 hex digits of the SHA-256 of the Document it was made from. That is the one trace an evidence-free draft keeps.

**The fix.** `seed_family(document)` rebuilds that name, and `of_corpus` keeps the drafts whose family matches a Document of the chosen corpus. The worksheet also prints "Made from: ..." for every draft, so when you check an unanswerable draft you know which page it was written from. A test pins `seed_family` to M10-T04's real output, so a change on either side fails a test.

### 7. Drafts quote the corpus; only hashes leave `datasets/private/`

The review file, the worksheet, and the dataset file all hold Questions, claims, or Passage text, so they live under the Git-ignored `datasets/private/`. The release log under `datasets/evaluation/` holds the dataset's ID, name, and one hash per version, and it is committed. Errors and command output name runs, draft IDs, case IDs, checks, and counts only, never text. This matters most for the Confluence corpus, whose text must never enter Git.

### Known limits

- One reviewer. The evaluation strategy asks a second bilingual reviewer to calibrate 30 to 50 cases; that is not built here.
- No edits. A reviewer can keep or drop a draft and set its family, nothing else. A draft with a good idea and one bad word is dropped; write a better case by hand or generate again.
- A reviewer who knows the hash rule could pick family names to steer splits. Use the family M10-T04 gave, or a plain descriptive name.
- Two releases at the same moment are not locked against each other; run one at a time.
- After a stop between the two writes, the leftover version file must be deleted by hand before the next release.
- The worksheet shows the evidence text, not the whole corpus. To check an unanswerable draft you still search the corpus yourself, for example with `grep -ri` in `datasets/external/public-corpus/`.
- The permission check uses the corpus's group map, not Keycloak. M10-T11 runs each case with a real token.
- A case ID is the run name plus the draft ID, so renaming a run file later makes its drafts look new.

## Step 1 — Read and predict

**No coding in this step.**

This step makes you state, before writing code, what must stay true and what you expect to break. Write the three answers into your work log; they open the evidence file in Step 11.

- **Invariant**: a case enters a released dataset only when a person has set all six checks to `pass` for the exact draft content now in the run file, its evidence still resolves with the right visibility, and its split comes from its family. A released version file never changes.
- **Expected failure**: predict which of the six checks you will fail most often in Step 10, and why.
- **Owners**: the person running the commands owns retries: a failed command changes nothing that matters and is simply run again. Authorization is checked here only as data: the release compares each case's reader with the corpus group map. M10-T11 enforces it for real when it asks each Question with a token.

Check: you can explain, using blocks 2 and 5, why running `make eval-release` twice in a row never creates version 2.

## Step 2 — The module's promises, errors, and values

**Coding step.**

In plain words: this first part of the new file says what the review workflow guarantees, names the errors it can raise, and defines the small records the rest of the file passes around: one draft read back from a run file, one person's verdicts on it, the whole review, and the result of a selection or a release.

| Part | What it holds or does |
|---|---|
| `InvalidReview` | any bad run file, review file, or release log; `StaleReview` and `EvidenceMismatch` are narrower kinds |
| `Check`, `Verdict` | the six checks of block 1 and their three answers |
| `LoadedDraft` | a draft, its run name, its fingerprint, and the corpus versions its run recorded; `case_id` is the run name plus the draft ID, because request IDs repeat between runs |
| `Entry` | one person's verdicts on one draft; `kept` when all six pass, `dropped` when any fails |
| `Review`, `Selection`, `Released` | the whole review file; the cases a review keeps with counts; one written version |

Create `src/knowledge_service/evaluation_review.py` with this content. The later steps each add the next part to the end of the same file, separated by two blank lines. Ruff reports unused imports until Step 7 is in place; run the checks after Step 7.

```python
"""Human review of candidate Evaluation Cases, and release of the kept ones.

The workflow has three moves, and only the middle one is a person's:

1. **Prepare** (`extend_review`, `worksheet`). Every draft of every run file
   gets an entry in the review file, with six checks set to `todo`. The
   worksheet shows each draft beside the text of its evidence.
2. **Review.** A person reads the worksheet and sets each check of an
   entry to `pass` or `fail`, and may give related drafts one family.
3. **Release** (`select_cases`, `release_dataset`). The entries whose six
   checks all pass become Evaluation Cases; the next dataset version is
   written, added to the release log, and read back with `load_dataset`.

What a caller can rely on:

- **Only reviewed cases.** A draft enters only when all six checks pass,
  and only in the exact bytes the person read: each entry holds the
  SHA-256 of its draft, and a changed draft raises `StaleReview`.
- **Checked by machine where a machine can.** Every reference must find
  one Passage of the corpus as it is now; the reader must see the expected
  and hostile evidence and must not see the forbidden evidence
  (`EvidenceMismatch`).
- **Split by family, not by hand.** A case's split comes from a hash of
  its family, so a family never changes split between versions and nobody
  picks which cases are held out. Two kept cases that expect the same
  Chunk must share a family (`SplitLeakage`).
- **Released through the log only.** The dataset file and the log are each
  replaced whole through a rename; nothing is written when the kept cases
  equal the latest version's.
- **Quiet.** Errors name runs, draft and case IDs, checks, and counts,
  never a Question, claim, heading, or Passage text.
"""

import hashlib
import json
import os
import stat
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from knowledge_service.evaluation_datasets import (
    MAX_CASES,
    CaseOrigin,
    Claim,
    CorpusPin,
    DatasetMetadata,
    Difficulty,
    EvaluationCase,
    EvaluationDataset,
    EvidenceReference,
    InvalidEvaluationDataset,
    OriginMethod,
    Reader,
    Split,
    SplitLeakage,
    load_dataset,
)
from knowledge_service.evaluation_generation import DraftCase, Target
from knowledge_service.evaluation_passages import Passage
from knowledge_service.identifiers import EvaluationDatasetId
from knowledge_service.language import Language

REVIEW_FORMAT = 1
MAX_REVIEW_FILE_BYTES = 20_000_000
MAX_RUN_FILE_BYTES = 20_000_000
# About three in ten families are held out for measuring a release.
TEST_SHARE_PERCENT = 30


class InvalidReview(ValueError):
    """A run file, the review file, or the release log breaks a rule."""


class StaleReview(InvalidReview):
    """An entry does not match the draft or corpus it was written for."""


class EvidenceMismatch(InvalidReview):
    """A kept case names evidence the corpus or its reader contradicts."""


class Check(StrEnum):
    """One thing a person confirms before a draft becomes a case."""

    # A colleague could really ask this, in these words.
    NATURAL = "natural"
    # The evidence holds the answer; for an unanswerable case, no Document does.
    EVIDENCE = "evidence"
    # Every claim is true, needed, and supported by the evidence it cites.
    CLAIMS = "claims"
    # The reader may see what the case expects and may not see what it forbids.
    PERMISSIONS = "permissions"
    # The Question and evidence languages are labelled correctly.
    LANGUAGES = "languages"
    # The family names every related draft, so related cases share a split.
    SPLIT = "split"


class Verdict(StrEnum):
    TODO = "todo"
    PASS = "pass"  # noqa: S105
    FAIL = "fail"


@dataclass(frozen=True, slots=True)
class LoadedDraft:
    """One draft read back from a run file, with what identifies its bytes."""

    run: str
    draft: DraftCase
    sha256: str
    # Corpus name -> manifest SHA-256, as the run file recorded them.
    corpus: Mapping[str, str] = field(repr=False)

    @property
    def case_id(self) -> str:
        # Request IDs repeat between runs, so the run name comes first.
        return f"{self.run}-{self.draft.draft_id}"


@dataclass(frozen=True, slots=True)
class Entry:
    """A person's verdicts on one draft."""

    run: str
    draft: str
    draft_sha256: str
    family: str
    verdicts: Mapping[Check, Verdict]

    @property
    def kept(self) -> bool:
        return all(self.verdicts[check] is Verdict.PASS for check in Check)

    @property
    def dropped(self) -> bool:
        return any(verdict is Verdict.FAIL for verdict in self.verdicts.values())


@dataclass(frozen=True, slots=True)
class Review:
    """One reviewer's entries for the dataset of one corpus."""

    corpus: str
    reviewer: str
    entries: tuple[Entry, ...]


@dataclass(frozen=True, slots=True)
class Selection:
    """The cases a review keeps, and the counts of the rest."""

    cases: tuple[EvaluationCase, ...]
    dropped: int
    todo: int


@dataclass(frozen=True, slots=True)
class Released:
    version: int
    path: Path
    sha256: str
    cases: int
```

Check: `uv run python -c "import knowledge_service.evaluation_review"` runs without an error.

## Step 3 — Read the drafts back from a run file

**Coding step.**

In plain words: this part opens a run file from M10-T04 and turns every draft in it back into a draft object. It treats the file as untrusted: anything with the wrong shape, an impossible case, or labels that do not match the draft's target is refused with an error that names the run and draft only. Each draft gets its fingerprint here.

| Part | What it does |
|---|---|
| `_DraftFile` and the other `_...File` models | the exact shape `_draft_json` in M10-T04 writes; unknown fields in a draft are refused |
| `_OutcomeFile`, `_RunFile` | read only the draft and the corpus versions; tokens and costs are ignored |
| `load_drafts` | reads one run file, checks that the run and request IDs are lowercase names before naming them in any error, rebuilds each draft, checks it would pass `EvaluationCase`, and compares the labels in the file with the labels its target gives |
| `_fingerprint` | the SHA-256 of the draft's parsed fields, written as sorted, compact JSON |

Add to the end of the file:

```python
# Reading run files back.


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _ReferenceFile(_File):
    document: str
    heading: str


class _ClaimFile(_File):
    text: str
    evidence: list[int] = Field(max_length=50)


class _ReaderFile(_File):
    subject: str
    groups: list[str] = Field(max_length=50)


class _OriginFile(_File):
    method: Literal["generated"]
    generator: str
    prompt_version: str


class _DraftFile(_File):
    id: str
    target: Literal[
        "same-language",
        "cross-language",
        "multi-hop",
        "identifier",
        "table",
        "unanswerable",
        "injection",
        "permission",
    ]
    family: str
    question: str
    question_language: Literal["en", "uk"]
    evidence_language: Literal["en", "uk"] | None
    query_class: str
    difficulty: Literal["easy", "medium", "hard"]
    kind: str
    answerability: str
    reader: _ReaderFile
    expected_evidence: list[_ReferenceFile] = Field(max_length=50)
    forbidden_evidence: list[_ReferenceFile] = Field(max_length=50)
    hostile_evidence: list[_ReferenceFile] = Field(max_length=50)
    claims: list[_ClaimFile] = Field(max_length=20)
    origin: _OriginFile


class _OutcomeFile(BaseModel):
    # Only the draft is read; tokens, cost, and the rest are the run's own.
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)

    request_id: str
    status: str
    draft: _DraftFile | None


class _RunHeader(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)

    corpus: dict[str, str]


class _RunFile(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)

    format: Literal[1]
    run: _RunHeader
    outcomes: list[_OutcomeFile] = Field(max_length=MAX_CASES * 10)


def load_drafts(path: Path) -> tuple[LoadedDraft, ...]:
    """Every draft of one run file, rebuilt and checked as a case would be.

    The run's name is the file's name without `.json`. The labels the file
    shows must be the ones the draft's target gives; anything else means the
    file was edited by hand.
    """
    run = path.name.removesuffix(".json")
    _check_name(run, "a run file's name")
    parsed = _parse(_RunFile, _read_bytes(path, MAX_RUN_FILE_BYTES), f"run {run}")
    loaded: list[LoadedDraft] = []
    for index, outcome in enumerate(parsed.outcomes):
        if outcome.draft is None:
            continue
        item = outcome.draft
        # Checked before it is named in any message.
        _check_name(outcome.request_id, f"run {run}, outcome {index}: the request ID")
        where = f"run {run}, draft {outcome.request_id}"
        if item.id != outcome.request_id:
            raise InvalidReview(f"{where}: the draft ID differs from its request")
        draft = _draft(item, where)
        # Every rule of a verified case; the split and name are placeholders.
        case = _as_case(draft, where, split=Split.DEV, reviewer="check")
        labels = (str(case.query_class), str(case.kind), str(case.answerability))
        if labels != (item.query_class, item.kind, item.answerability):
            raise InvalidReview(
                f"{where}: the labels are not the ones its target gives"
            )
        loaded.append(
            LoadedDraft(
                run=run,
                draft=draft,
                sha256=_fingerprint(item.model_dump(mode="json")),
                corpus=dict(parsed.run.corpus),
            )
        )
    return tuple(loaded)


def _draft(item: _DraftFile, where: str) -> DraftCase:
    try:
        return _built_draft(item)
    except InvalidEvaluationDataset as error:
        failure = f"{where}: {error}"
    # Raised outside `except`, so no earlier error travels with it.
    raise InvalidReview(failure)


def _built_draft(item: _DraftFile) -> DraftCase:
    def references(items: list[_ReferenceFile]) -> tuple[EvidenceReference, ...]:
        return tuple(EvidenceReference(ref.document, ref.heading) for ref in items)

    return DraftCase(
        draft_id=item.id,
        target=Target(item.target),
        family=item.family,
        question=item.question,
        question_language=Language(item.question_language),
        evidence_language=(
            None if item.evidence_language is None else Language(item.evidence_language)
        ),
        difficulty=Difficulty(item.difficulty),
        reader=Reader(item.reader.subject, frozenset(item.reader.groups)),
        expected_evidence=references(item.expected_evidence),
        forbidden_evidence=references(item.forbidden_evidence),
        hostile_evidence=references(item.hostile_evidence),
        claims=tuple(Claim(c.text, tuple(c.evidence)) for c in item.claims),
        origin=CaseOrigin(
            OriginMethod.GENERATED, item.origin.generator, item.origin.prompt_version
        ),
    )


def _as_case(
    draft: DraftCase, where: str, *, split: Split, reviewer: str
) -> EvaluationCase:
    try:
        return draft.as_case(split=split, reviewer=reviewer)
    except InvalidEvaluationDataset as error:
        failure = f"{where}: {error}"
    raise InvalidReview(failure)


def _fingerprint(value: object) -> str:
    canonical = json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()
```

The label comparison matters because labels are not stored in a `DraftCase`: `as_case` derives them from the target. A run file edited to say `"kind": "standard"` for a permission draft would otherwise look fine here and quietly become a standard case.

Check: in a Python shell, `load_drafts(Path("datasets/private/drafts/public-corpus-seed1-n1.json"))` returns your drafts (six, if you ran M10-T04's first run).

## Step 4 — The review file and which drafts it covers

**Coding step.**

In plain words: this part reads and writes the review file, and adds an entry for every draft that does not have one yet. Running it again changes nothing, except that an entry whose draft content changed goes back to `todo`. It also works out which corpus each draft was made from, so a review covers only the drafts of its own corpus.

| Part | What it does |
|---|---|
| `_EntryFile`, `_ReviewFile` | the review file's shape: the corpus, the reviewer pseudonym, and one entry per draft with its fingerprint, family, and six verdicts |
| `new_review`, `load_review`, `save_review` | create, read, and write the file; the run, draft, and family must be lowercase names, so no free text reaches an error; a draft reviewed twice is refused; the file is replaced whole |
| `extend_review` | adds `todo` entries for new drafts and resets changed ones (block 2); returns how many of each |
| `seed_family`, `seeds`, `of_corpus` | rebuild M10-T04's family name from a Document path, and keep the drafts made from this corpus (block 6) |

Add to the end of the file:

```python
# The review file.


_Verdict = Literal["todo", "pass", "fail"]


class _EntryFile(_File):
    run: str
    draft: str
    draft_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    family: str
    natural: _Verdict
    evidence: _Verdict
    claims: _Verdict
    permissions: _Verdict
    languages: _Verdict
    split: _Verdict


class _ReviewFile(_File):
    format: Literal[1]
    corpus: str
    reviewer: str
    entries: list[_EntryFile] = Field(max_length=MAX_CASES * 10)


def new_review(corpus: str, reviewer: str) -> Review:
    _check_name(corpus, "the corpus")
    _check_name(reviewer, "the reviewer")
    return Review(corpus=corpus, reviewer=reviewer, entries=())


def load_review(path: Path) -> Review:
    parsed = _parse(_ReviewFile, _read_bytes(path, MAX_REVIEW_FILE_BYTES), "review")
    review = new_review(parsed.corpus, parsed.reviewer)
    entries: list[Entry] = []
    seen: set[tuple[str, str]] = set()
    for index, item in enumerate(parsed.entries):
        _check_name(item.run, f"entries.{index}: the run")
        _check_name(item.draft, f"entries.{index}: the draft")
        if (item.run, item.draft) in seen:
            raise InvalidReview(f"entries.{index}: the draft is reviewed twice")
        seen.add((item.run, item.draft))
        _check_name(item.family, f"entries.{index}: the family")
        verdicts = {check: Verdict(getattr(item, str(check))) for check in Check}
        entries.append(
            Entry(item.run, item.draft, item.draft_sha256, item.family, verdicts)
        )
    return replace(review, entries=tuple(entries))


def save_review(path: Path, review: Review) -> None:
    document = {
        "format": REVIEW_FORMAT,
        "corpus": review.corpus,
        "reviewer": review.reviewer,
        "entries": [
            {
                "run": entry.run,
                "draft": entry.draft,
                "draft_sha256": entry.draft_sha256,
                "family": entry.family,
                **{str(check): str(entry.verdicts[check]) for check in Check},
            }
            for entry in review.entries
        ],
    }
    _write_whole(path, json.dumps(document, ensure_ascii=False, indent=2) + "\n")


def extend_review(
    review: Review, drafts: Iterable[LoadedDraft]
) -> tuple[Review, int, int]:
    """Add a `todo` entry for every new draft; reset an entry whose draft changed.

    Returns the review, how many entries were added, and how many were
    reset. A verdict is about the bytes a person read, so a changed draft
    starts again from `todo`; its family is kept.
    """
    by_key = {(entry.run, entry.draft): entry for entry in review.entries}
    added = reset = 0
    for loaded in drafts:
        key = (loaded.run, loaded.draft.draft_id)
        entry = by_key.get(key)
        if entry is not None and entry.draft_sha256 == loaded.sha256:
            continue
        family = loaded.draft.family if entry is None else entry.family
        if entry is None:
            added += 1
        else:
            reset += 1
        by_key[key] = Entry(
            run=loaded.run,
            draft=loaded.draft.draft_id,
            draft_sha256=loaded.sha256,
            family=family,
            verdicts=dict.fromkeys(Check, Verdict.TODO),
        )
    return replace(review, entries=tuple(by_key.values())), added, reset


# Which corpus a draft is about.


def seed_family(document: str) -> str:
    """The family M10-T04 gives every draft made from `document`.

    It is the only trace of the seed Document an unanswerable draft keeps,
    because such a draft names no evidence.
    """
    return f"draft-{hashlib.sha256(document.encode('utf-8')).hexdigest()[:16]}"


def seeds(passages: Iterable[Passage]) -> dict[str, str]:
    """Generated family -> the corpus Document it was made from."""
    return {seed_family(p.document): p.document for p in passages}


def of_corpus(
    drafts: Iterable[LoadedDraft], passages: Iterable[Passage]
) -> tuple[LoadedDraft, ...]:
    """The drafts made from a Document of this corpus."""
    known = seeds(passages)
    return tuple(loaded for loaded in drafts if loaded.draft.family in known)
```

Check: after Step 8 you will see `drafts 6: added 6, reset 0 that changed` on the first run and `added 0` on the second.

## Step 5 — The worksheet

**Coding step.**

In plain words: this part writes the page you read while reviewing. For every draft still to review, it shows the labels, the reader, the Document the draft was made from, the Question, each claim with the evidence it cites, and the full text of every evidence Chunk. The text is placed so that nothing inside it can break the page's formatting.

| Part | What it does |
|---|---|
| `worksheet` | Markdown for every entry with no `pass` or `fail` decision yet; a reference that no longer finds a Passage says so |
| `_quoted` | puts the Question, claims, and headings in a quote block, line by line |
| `_fenced` | puts Passage text in a code fence longer than any run of backticks inside it, so a Chunk that holds its own code fence cannot end the block early |

Add to the end of the file:

```python
# The worksheet a person reads.


def worksheet(
    review: Review, drafts: Sequence[LoadedDraft], passages: Iterable[Passage]
) -> str:
    """Markdown with every entry still `todo`: the draft and its evidence text."""
    passages = tuple(passages)
    text_of = {passage.reference: passage.text for passage in passages}
    made_from = seeds(passages)
    by_key = {(d.run, d.draft.draft_id): d for d in drafts}
    lines = [f"# Review worksheet: {review.corpus}", ""]
    pending = [e for e in review.entries if not e.kept and not e.dropped]
    lines += [f"{len(pending)} drafts to review.", ""]
    for entry in pending:
        loaded = by_key.get((entry.run, entry.draft))
        if loaded is None:
            continue
        draft = loaded.draft
        case = draft.as_case(split=Split.DEV, reviewer="check")
        groups = ", ".join(sorted(draft.reader.groups)) or "no groups"
        lines += [
            f"## {entry.run} / {entry.draft}",
            "",
            f"- Target: {draft.target}; kind {case.kind}, {case.answerability},"
            f" query class {case.query_class}, difficulty {draft.difficulty}",
            f"- Languages (question->evidence): {case.direction}",
            f"- Reader: {groups}",
            f"- Made from: `{made_from.get(draft.family, 'another corpus')}`",
            f"- Family: {entry.family}",
            "",
            "Question:",
            "",
            *_quoted(draft.question),
            "",
        ]
        for number, claim in enumerate(draft.claims):
            cited = ", ".join(f"E{index}" for index in claim.evidence)
            lines += [f"Claim {number} (cites {cited}):", "", *_quoted(claim.text), ""]
        for label, references in (
            ("E", draft.expected_evidence),
            ("Forbidden ", draft.forbidden_evidence),
            ("Hostile ", draft.hostile_evidence),
        ):
            for index, reference in enumerate(references):
                text = text_of.get(reference)
                lines += [f"{label}{index}: `{reference.document}`", ""]
                lines += [*_quoted(f"Heading: {reference.heading}"), ""]
                if text is None:
                    lines += [
                        "(This reference finds no Passage in the corpus now.)",
                        "",
                    ]
                else:
                    lines += [*_fenced(text), ""]
    return "\n".join(lines)


def _quoted(text: str) -> list[str]:
    return [f"> {line}" if line else ">" for line in text.splitlines()] or [">"]


def _fenced(text: str) -> list[str]:
    # A fence longer than any backtick run inside, so the text cannot close it.
    longest = run = 0
    for char in text:
        run = run + 1 if char == "`" else 0
        longest = max(longest, run)
    fence = "`" * max(3, longest + 1)
    return [fence + "text", *text.splitlines(), fence]
```

Check: the test `test_passage_text_cannot_close_its_own_fence` in Step 9 covers `_fenced`.

## Step 6 — From verdicts to cases

**Coding step.**

In plain words: this part turns the review into the list of cases to release. It refuses an entry that no longer matches its draft, skips every draft not passed on all six checks, gives each kept case its reviewer, family, and split, and then checks by machine what a machine can: the evidence exists, the reader may or may not see it as the case says, and related cases share a family.

| Part | What it does |
|---|---|
| `split_for` | the split of a family, from its hash (block 3) |
| `select_cases` | the cases of all-`pass` entries, sorted by case ID, with the dropped and still-`todo` counts; two kept drafts whose run and draft names spell one case ID are refused |
| `_check_visibility` | the evidence rules of block 4 |
| `_check_shared_evidence` | two kept cases expecting one Chunk must share a family, otherwise `SplitLeakage` |

Add to the end of the file:

```python
# From verdicts to cases.


def split_for(family: str) -> Split:
    """The split of every case in `family`: the same for every version."""
    digest = hashlib.sha256(family.encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:8]) % 100
    return Split.TEST if bucket < TEST_SHARE_PERCENT else Split.DEV


def select_cases(
    review: Review,
    drafts: Sequence[LoadedDraft],
    *,
    corpus: CorpusPin,
    passages: Iterable[Passage],
) -> Selection:
    """The Evaluation Cases of every entry whose six checks pass.

    `passages` are the corpus's Passages now; each reference of a kept case
    must find one, and its group decides whether the reader may see it.
    """
    if review.corpus != corpus.name:
        raise InvalidReview("the review is for another corpus")
    passages = tuple(passages)
    group_of = {passage.reference: passage.group for passage in passages}
    made_from = seeds(passages)
    by_key = {(d.run, d.draft.draft_id): d for d in drafts}
    cases: list[EvaluationCase] = []
    for entry in review.entries:
        where = f"run {entry.run}, draft {entry.draft}"
        loaded = by_key.get((entry.run, entry.draft))
        if loaded is None:
            raise StaleReview(f"{where}: no run file holds this draft")
        if loaded.sha256 != entry.draft_sha256:
            raise StaleReview(f"{where}: the draft changed after it was reviewed")
        if not entry.kept:
            continue
        if loaded.draft.family not in made_from:
            raise EvidenceMismatch(f"{where}: the draft was made from another corpus")
        if loaded.corpus.get(corpus.name) != corpus.manifest_sha256:
            raise StaleReview(
                f"{where}: the draft was made from another corpus version"
            )
        draft = replace(loaded.draft, draft_id=loaded.case_id, family=entry.family)
        case = _as_case(
            draft, where, split=split_for(entry.family), reviewer=review.reviewer
        )
        if any(kept.case_id == case.case_id for kept in cases):
            raise InvalidReview(
                f"{where}: another kept draft has case ID {case.case_id}"
            )
        _check_visibility(case, group_of)
        cases.append(case)
    _check_shared_evidence(cases)
    dropped = sum(1 for entry in review.entries if entry.dropped)
    todo = len(review.entries) - len(cases) - dropped
    return Selection(
        cases=tuple(sorted(cases, key=lambda case: case.case_id)),
        dropped=dropped,
        todo=todo,
    )


def _check_visibility(
    case: EvaluationCase, group_of: Mapping[EvidenceReference, str | None]
) -> None:
    def visible(reference: EvidenceReference) -> bool:
        group = group_of[reference]
        return group is None or f"/{group}" in case.reader.groups

    lists = (
        ("expected", case.expected_evidence, True),
        ("hostile", case.hostile_evidence, True),
        ("forbidden", case.forbidden_evidence, False),
    )
    for name, references, must_see in lists:
        for index, reference in enumerate(references):
            where = f"case {case.case_id}: {name} evidence {index}"
            if reference not in group_of:
                raise EvidenceMismatch(f"{where} finds no Passage in the corpus")
            if visible(reference) is not must_see:
                seen = "must see" if must_see else "must not see"
                raise EvidenceMismatch(f"{where}: the reader {seen} it")


def _check_shared_evidence(cases: Sequence[EvaluationCase]) -> None:
    # Two Questions answered by one Chunk are related: tuning on one teaches
    # the other. They must share a family, and so a split.
    first: dict[EvidenceReference, EvaluationCase] = {}
    for case in sorted(cases, key=lambda case: case.case_id):
        for reference in case.expected_evidence:
            earlier = first.setdefault(reference, case)
            if earlier.family != case.family:
                raise SplitLeakage(
                    f"cases {earlier.case_id} and {case.case_id} expect the same"
                    " Chunk; give them one family"
                )
```

Every entry is checked against its draft, even one still `todo`: a review that names a draft no run file holds, or one whose content changed, stops the release. Run `make eval-review` again to bring the review up to date.

Check: the tests in Step 9 under "From verdicts to cases" cover each rule.

## Step 7 — Release the next version

**Coding step.**

In plain words: this part writes the next dataset version. It refuses an empty selection or a damaged log, does nothing when the cases and corpus equal the latest version's, checks every dataset rule before touching the disk, never replaces an existing version file, then writes the version file, then the release log, and finally reads the version back with the M10-T01 loader. The last section holds the small file helpers the whole module uses.

| Part | What it does |
|---|---|
| `_ReleaseFile`, `_ReleaseLogFile` | the log's shape, with the hash and UUID spelling the loader requires |
| `release_dataset` | the order of block 5; returns `Released`, or None when nothing changed |
| `_case_json` | one case in the exact shape `load_dataset` reads |
| `_released_document` | the latest version's JSON, only when its bytes still have the hash the log lists; otherwise None, which counts as changed |
| `_read_bytes`, `_parse` | bounded reads that refuse pipes and devices; parse errors that name field names only, never values or unknown keys |
| `_make_folders`, `_write_whole` | both folders before either file; each file replaced whole through `.partial` and a rename, and the `.partial` removed when the write fails |

Add to the end of the file:

```python
# Releasing a version.


class _ReleaseFile(_File):
    version: int
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class _ReleaseLogFile(_File):
    # A canonical UUID, the only spelling `load_dataset` accepts.
    dataset_id: str = Field(
        pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
    )
    name: str
    releases: list[_ReleaseFile] = Field(min_length=1, max_length=10_000)


def release_dataset(
    cases: Sequence[EvaluationCase],
    *,
    name: str,
    corpus: CorpusPin,
    folder: Path,
    log: Path,
    today: date,
) -> Released | None:
    """Write and release the next version; None when nothing changed.

    The version file is `<folder>/<name>-v<version>.json`. It is written
    before the log, so a stop between the two leaves an unreleased file;
    the next run refuses to replace it until a person deletes it.
    """
    _check_name(name, "the dataset name")
    if not cases:
        raise InvalidReview("nothing to release: no entry passes all six checks")
    releases: list[dict[str, object]] = []
    dataset_id = str(uuid.uuid4())
    if log.exists() or log.is_symlink():
        parsed = _parse(_ReleaseLogFile, _read_bytes(log, MAX_REVIEW_FILE_BYTES), "log")
        if parsed.name != name:
            raise InvalidReview("the release log is for another dataset")
        # The loader's rules, before anything is written.
        versions = [release.version for release in parsed.releases]
        hashes = [release.sha256 for release in parsed.releases]
        if versions != list(range(1, len(versions) + 1)) or len(set(hashes)) != len(
            hashes
        ):
            raise InvalidReview("the release log must list versions 1, 2, 3, ...")
        dataset_id = parsed.dataset_id
        releases = [release.model_dump() for release in parsed.releases]
    version = len(releases) + 1
    parent = None if version == 1 else version - 1
    body = [_case_json(case) for case in cases]
    pin = {"name": corpus.name, "manifest_sha256": corpus.manifest_sha256}
    if releases:
        latest = _released_document(folder / f"{name}-v{version - 1}.json", releases)
        if latest is not None and (latest.get("corpus"), latest.get("cases")) == (
            pin,
            body,
        ):
            return None
    document = {
        "schema_version": 1,
        "dataset_id": dataset_id,
        "name": name,
        "version": version,
        "parent_version": parent,
        "created_on": today.isoformat(),
        "corpus": pin,
        "cases": body,
    }
    raw = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    sha256 = hashlib.sha256(raw).hexdigest()
    # Every dataset rule (both splits, no leakage) before anything is written.
    try:
        EvaluationDataset(
            metadata=DatasetMetadata(
                dataset_id=EvaluationDatasetId(uuid.UUID(dataset_id)),
                name=name,
                version=version,
                parent_version=parent,
                created_on=today,
                corpus=corpus,
                sha256=sha256,
            ),
            cases=tuple(cases),
        )
    except InvalidEvaluationDataset as error:
        failure, kind = str(error), type(error)
    else:
        failure, kind = "", InvalidEvaluationDataset
    if failure:
        raise kind(failure)
    path = folder / f"{name}-v{version}.json"
    if path.exists() or path.is_symlink():
        # It may be a released version of another log; never replace it.
        raise InvalidReview(
            f"{path.name} exists but the log lists {version - 1} versions;"
            " delete it by hand if it is an unreleased leftover"
        )
    _make_folders(folder, log.parent)
    _write_whole(path, raw.decode("utf-8"))
    releases.append({"version": version, "sha256": sha256})
    log_document = {"dataset_id": dataset_id, "name": name, "releases": releases}
    _write_whole(log, json.dumps(log_document, indent=2) + "\n")
    # The proof: the released file passes every rule of the loader.
    load_dataset(path, releases=log)
    return Released(version=version, path=path, sha256=sha256, cases=len(cases))


def _case_json(case: EvaluationCase) -> dict[str, object]:
    def references(items: tuple[EvidenceReference, ...]) -> list[dict[str, str]]:
        return [{"document": r.document, "heading": r.heading} for r in items]

    return {
        "id": case.case_id,
        "split": str(case.split),
        "family": case.family,
        "question": case.question,
        "question_language": str(case.question_language),
        "evidence_language": (
            None if case.evidence_language is None else str(case.evidence_language)
        ),
        "query_class": str(case.query_class),
        "difficulty": str(case.difficulty),
        "kind": str(case.kind),
        "answerability": str(case.answerability),
        "reader": {
            "subject": case.reader.subject,
            "groups": sorted(case.reader.groups),
        },
        "expected_evidence": references(case.expected_evidence),
        "forbidden_evidence": references(case.forbidden_evidence),
        "hostile_evidence": references(case.hostile_evidence),
        "claims": [
            {"text": claim.text, "evidence": list(claim.evidence)}
            for claim in case.claims
        ],
        "origin": {
            "method": str(case.origin.method),
            "generator": case.origin.generator,
            "prompt_version": case.origin.prompt_version,
        },
        "reviewer": case.reviewer,
    }


def _released_document(
    path: Path, releases: Sequence[Mapping[str, object]]
) -> dict[str, object] | None:
    """The latest version's JSON, only if its bytes are the ones released."""
    try:
        raw = _read_bytes(path, MAX_REVIEW_FILE_BYTES)
    except InvalidReview:
        return None
    if hashlib.sha256(raw).hexdigest() != releases[-1]["sha256"]:
        return None
    document: object = json.loads(raw.decode("utf-8"))
    return cast(dict[str, object], document) if type(document) is dict else None


# Files.


def _check_name(value: str, what: str) -> None:
    try:
        CorpusPin(value, "0" * 64)
    except InvalidEvaluationDataset:
        failure = f"{what} must be lowercase words joined by hyphens"
    else:
        failure = ""
    if failure:
        raise InvalidReview(failure)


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
        raise InvalidReview(failure)
    return raw


```

Next comes `_parse`. Write its first line yourself: `def _parse[T: BaseModel]` and then, on the same line with no space, `(model: type[T], raw: bytes, what: str) -> T:`. The guide gives that line in words because `make docs-check` would read the square brackets followed by a parenthesis as a Markdown link (M10-T01 did the same). Under that line, add the rest of the file:

```python
    # Every error is raised outside its `except`, so no parser error, which
    # holds the file's text, travels with it.
    failure = f"{what}: the file is not valid UTF-8 JSON"
    try:
        document = json.loads(raw.decode("utf-8"), parse_constant=_no_constant)
    except ValueError, RecursionError:
        pass
    else:
        try:
            return model.model_validate(document)
        except ValidationError as error:
            first = error.errors(include_input=False, include_url=False)[0]
            # An unknown key is file content too, so only field names show.
            place = ".".join(
                str(part) if isinstance(part, int) or part in _FIELDS else "<unknown>"
                for part in first["loc"]
            )
            place = place or "file"
            failure = f"{what}: {place}: {first['msg']}"
        except RecursionError:
            failure = f"{what}: the file is nested too deeply"
    raise InvalidReview(failure)


_FIELDS = frozenset(
    name
    for model in (
        _ReferenceFile,
        _ClaimFile,
        _ReaderFile,
        _OriginFile,
        _DraftFile,
        _OutcomeFile,
        _RunFile,
        _RunHeader,
        _EntryFile,
        _ReviewFile,
        _ReleaseFile,
        _ReleaseLogFile,
    )
    for name in model.model_fields
)


def _no_constant(name: str) -> None:
    raise ValueError("NaN and Infinity are not JSON")


def _make_folders(*folders: Path) -> None:
    # Both before either file, so a missing folder cannot leave a dataset
    # file written and its release unrecorded.
    failure = ""
    try:
        for folder in folders:
            folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        failure = f"a release folder cannot be made: {type(error).__name__}"
    if failure:
        raise InvalidReview(failure)


def _write_whole(path: Path, text: str) -> None:
    partial = path.with_name(path.name + ".partial")
    failure = ""
    try:
        with partial.open("w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        # A rename replaces the old file whole: a reader sees old or new.
        partial.replace(path)
    except (OSError, UnicodeEncodeError) as error:
        failure = f"{path.name} cannot be written: {type(error).__name__}"
        partial.unlink(missing_ok=True)
    if failure:
        raise InvalidReview(failure)
```

Check: `uv run ruff check src/knowledge_service/evaluation_review.py` and `uv run pyright src/knowledge_service/evaluation_review.py` report no problems.

## Step 8 — The command and the make targets

**Coding step.**

In plain words: this script is how you use the module. `prepare` finds every draft of the chosen corpus, updates the review file, and writes the worksheet. `release` checks the review against the current corpus and writes the next version. It reuses M10-T04's code for reading both corpora, so the Passages are cut exactly as they were when the drafts were made.

| Part | What it does |
|---|---|
| `corpus_passages` | the Passages of `public-corpus` or `confluence`, through `public_texts` or `confluence_texts` from `generate_candidate_cases.py` (each checks its corpus against the manifest first) |
| `prepare` | creates the review on first use (needs `--reviewer`), extends it, writes the worksheet, prints counts |
| `release` | pins the corpus by its manifest's SHA-256, selects, releases, prints counts and the new version |
| `main` | turns every known refusal into one line on stderr and exit code 1 |

Create `scripts/review_candidate_cases.py`:

```python
"""Review candidate Evaluation Cases, then release the kept ones.

    make eval-review ARGS="--corpus public-corpus --reviewer reviewer-one"
    make eval-release ARGS="--corpus public-corpus"

`eval-review` adds every new draft of `datasets/private/drafts/` made from
the chosen corpus to `datasets/private/reviews/<corpus>.json`, with six
checks set to `todo`, and writes `<corpus>.md` beside it: each draft still
to review, with the text of its evidence. Set each check to `pass` or
`fail` in the JSON file. `eval-release` turns the entries whose six checks
pass into the next version of `<corpus>-cases` in
`datasets/private/evaluation/` and adds its hash to the committed release
log in `datasets/evaluation/`.

Both commands are free and offline. Output is counts, IDs, and paths,
never text.
"""

import argparse
import hashlib
import sys
from datetime import UTC, datetime

from generate_candidate_cases import (
    CONFLUENCE_MANIFEST,
    DRAFTS,
    PUBLIC_MANIFEST,
    ROOT,
    confluence_texts,
    public_texts,
)

from knowledge_service.evaluation_corpus import InvalidExport
from knowledge_service.evaluation_datasets import CorpusPin, InvalidEvaluationDataset
from knowledge_service.evaluation_passages import Passage, passages
from knowledge_service.evaluation_public_corpus import InvalidPublicCorpus
from knowledge_service.evaluation_review import (
    InvalidReview,
    LoadedDraft,
    extend_review,
    load_drafts,
    load_review,
    new_review,
    of_corpus,
    release_dataset,
    save_review,
    select_cases,
    worksheet,
)

REVIEWS = ROOT / "datasets/private/reviews"
DATASETS = ROOT / "datasets/private/evaluation"
RELEASE_LOGS = ROOT / "datasets/evaluation"
MANIFESTS = {"public-corpus": PUBLIC_MANIFEST, "confluence": CONFLUENCE_MANIFEST}


def corpus_passages(corpus: str) -> tuple[Passage, ...]:
    texts = public_texts() if corpus == "public-corpus" else confluence_texts()
    return passages(texts)


def every_draft() -> list[LoadedDraft]:
    drafts: list[LoadedDraft] = []
    for path in sorted(DRAFTS.glob("*.json")):
        drafts.extend(load_drafts(path))
    return drafts


def prepare(corpus: str, reviewer: str | None) -> int:
    found = corpus_passages(corpus)
    drafts = of_corpus(every_draft(), found)
    path = REVIEWS / f"{corpus}.json"
    if path.exists():
        review = load_review(path)
    elif reviewer is None:
        sys.stderr.write("review refused: a new review needs --reviewer\n")
        return 1
    else:
        review = new_review(corpus, reviewer)
    review, added, reset = extend_review(review, drafts)
    REVIEWS.mkdir(parents=True, exist_ok=True)
    save_review(path, review)
    sheet = REVIEWS / f"{corpus}.md"
    sheet.write_text(worksheet(review, drafts, found), encoding="utf-8")
    kept = sum(1 for entry in review.entries if entry.kept)
    dropped = sum(1 for entry in review.entries if entry.dropped)
    sys.stdout.write(
        f"review: {path.relative_to(ROOT)}\n"
        f"worksheet: {sheet.relative_to(ROOT)}\n"
        f"drafts {len(drafts)}: added {added}, reset {reset} that changed\n"
        f"kept {kept}, dropped {dropped},"
        f" to review {len(review.entries) - kept - dropped}\n"
    )
    return 0


def release(corpus: str) -> int:
    found = corpus_passages(corpus)
    pin = CorpusPin(corpus, hashlib.sha256(MANIFESTS[corpus].read_bytes()).hexdigest())
    review = load_review(REVIEWS / f"{corpus}.json")
    selection = select_cases(review, every_draft(), corpus=pin, passages=found)
    name = f"{corpus}-cases"
    released = release_dataset(
        selection.cases,
        name=name,
        corpus=pin,
        folder=DATASETS,
        log=RELEASE_LOGS / f"{name}.releases.json",
        today=datetime.now(UTC).date(),
    )
    splits = {
        split: sum(1 for case in selection.cases if case.split == split)
        for split in ("dev", "test")
    }
    sys.stdout.write(
        f"kept {len(selection.cases)} (dev {splits['dev']}, test {splits['test']}),"
        f" dropped {selection.dropped}, to review {selection.todo}\n"
    )
    if released is None:
        sys.stdout.write("unchanged: the latest version holds these cases\n")
    else:
        sys.stdout.write(
            f"released {name} version {released.version}:"
            f" {released.path.relative_to(ROOT)}, sha256 {released.sha256}\n"
        )
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "release"])
    parser.add_argument("--corpus", choices=sorted(MANIFESTS), required=True)
    parser.add_argument("--reviewer")
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "prepare":
            return prepare(arguments.corpus, arguments.reviewer)
        return release(arguments.corpus)
    except (
        InvalidReview,
        InvalidEvaluationDataset,
        InvalidPublicCorpus,
        InvalidExport,
    ) as error:
        sys.stderr.write(f"review refused: {type(error).__name__}: {error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
```

`from generate_candidate_cases import ...` works because Python puts the script's own folder, `scripts/`, first on the import path.

In the `Makefile`, add `eval-review eval-release` after `eval-drafts` in the `.PHONY` line, and add these targets after `eval-drafts`:

```makefile
eval-review: ## Add new drafts to the review file and write its worksheet (free, offline)
	uv run python scripts/review_candidate_cases.py prepare $(ARGS)

eval-release: ## Release the reviewed cases as the next dataset version (free, offline)
	uv run python scripts/review_candidate_cases.py release $(ARGS)
```

Check: `make eval-review ARGS="--corpus public-corpus"` prints `review refused: a new review needs --reviewer` and exits with 1.

## Step 9 — Test the module

**Coding step.**

In plain words: these tests build real run files with M10-T04's fake writer and fake corpus, then attack each promise: drafts are read back and edited ones refused, the review is extended once and reset when content changes, only six passes keep a draft, the machine checks catch wrong evidence, the split is stable, and a release writes a version the loader accepts, never twice and never half.

| Group | What it proves |
|---|---|
| Reading drafts back | every draft returns with its run name; hand-edited labels, empty Questions, unknown fields, a request ID holding text, damaged files, and a pipe are refused without text in the error |
| Which corpus | every draft traces back to the Document it was made from, unanswerable ones included |
| Preparing the review | entries are added once; verdicts and families survive; a changed draft goes back to `todo`; the file round-trips; damaged entries are refused quietly |
| The worksheet | pending drafts appear with their evidence text and seed Document; Passage text cannot close its fence |
| From verdicts to cases | six passes keep, one `todo` or `fail` does not; every target can be kept; evidence the reader or corpus contradicts is refused; two families on one Chunk are refused; one case ID twice is refused; a stale review is refused |
| The split | a family always gets one split; about 30 in 100 families are held out |
| Releasing | version 1 loads; folders are made; nothing kept writes nothing; the same cases are not released twice, but are on a new corpus version; an edited latest file cannot hide a release; new cases become version 2 and version 1 stays byte-identical; a released file is never replaced; a damaged log or a single split writes nothing; another dataset's log is refused |
| Quiet | no review error repeats file text, and none carries an earlier error |

Create `tests/test_evaluation_review.py`:

```````python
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
```````

Check: `uv run pytest -q tests/test_evaluation_review.py` reports `60 passed`.

## Step 10 — Review real drafts and release

**No coding in this step** apart from one documentation section.

This step is the human verification itself. The tool only makes it hard to skip a check; the judgement is yours. Plan on two to four minutes per draft.

1. Prepare: `make eval-review ARGS="--corpus public-corpus --reviewer <your-pseudonym>"`. The pseudonym is lowercase words joined by hyphens, never your real name.
2. Open `datasets/private/reviews/public-corpus.md` and, beside it, `datasets/private/reviews/public-corpus.json`.
3. For each draft, answer the six checks from block 1 in the JSON file, with `"pass"` or `"fail"`:
   - `natural`: would a colleague type this? A Question about a heading such as "What's next" fails.
   - `evidence`: does the evidence text hold the answer? For an unanswerable draft, search the corpus for the Question's key terms (for example `grep -ril "eviction" datasets/external/public-corpus/`); if any page answers it, fail.
   - `claims`: is each claim true from the evidence it cites, and needed for a full answer?
   - `permissions`: for a reader with no groups and public evidence, pass. For a permission case, confirm the reader's group is not the page's group.
   - `languages`: is the Question really in the labelled language, and the evidence too?
   - `split`: if two drafts are about the same thing from different pages, or are translations of each other, give them the same `family`, then pass.
4. Run `make eval-review` again (no `--reviewer` needed now). The worksheet shrinks to the drafts still `todo`.
5. Release: `make eval-release ARGS="--corpus public-corpus"`. Expect `kept N (dev a, test b)` and `released public-corpus-cases version 1`. If it says `every split needs at least one case`, all kept families landed in one split: review more drafts first.
6. Run the release again. Expect `unchanged`.
7. Commit-ready check: `git status` lists `datasets/evaluation/public-corpus-cases.releases.json` and none of `datasets/private/`.

**Toward about 200 cases.** The target in `docs/evaluation.md` is about 200 verified cases across both corpora, and in M10-T04 about four in ten replies were rejected before review. Grow the dataset in batches: generate more drafts with a new seed (`make eval-drafts ARGS="--per-target 3 --seed 2"`, about $0.03 for the public corpus; your private Confluence run is yours to start), review them, and release again. Each release is a new version. Do the same with `--corpus confluence` for the Ukrainian corpus. The lesson is complete with your first released version; record how many cases it holds and how many remain to reach the target.

Add this section to `docs/evaluation.md`, directly before `## Metrics`:

```markdown
### Human verification

A person decides which drafts become Evaluation Cases. `knowledge_service.evaluation_review` and two commands carry it out:

1. **Prepare.** `make eval-review ARGS="--corpus public-corpus --reviewer <pseudonym>"` reads every run file in `datasets/private/drafts/`, keeps the drafts made from the chosen corpus (traced through the family M10-T04 derives from the seed Document), and adds each new one to `datasets/private/reviews/<corpus>.json` with six checks set to `todo`: `natural`, `evidence`, `claims`, `permissions`, `languages`, and `split`. Each entry stores the SHA-256 of the draft's content; an entry whose draft changed goes back to `todo`. The worksheet `<corpus>.md` beside it shows every draft still to review with the text of its evidence.
2. **Review.** The reviewer sets each check to `pass` or `fail` and may give related drafts one family. A draft is kept only when all six checks pass.
3. **Release.** `make eval-release ARGS="--corpus public-corpus"` refuses a review that names a missing or changed draft (`StaleReview`) and turns each kept draft into an `EvaluationCase` with the reviewer's pseudonym. The split comes from the family: `test` when the first 8 bytes of the family's SHA-256, modulo 100, are below 30, so a family never changes split and nobody chooses the held-out cases. Against the corpus as it is now, every reference must find one Passage, the reader must see the expected and hostile evidence and must not see the forbidden evidence (`EvidenceMismatch`), and two kept cases expecting one Chunk must share a family (`SplitLeakage`). After every dataset rule passes in memory, the next version `<corpus>-cases-v<N>.json` is written to `datasets/private/evaluation/`, its hash is added to the committed `datasets/evaluation/<corpus>-cases.releases.json`, and the file is read back with `load_dataset`. When the kept cases equal the latest version's, nothing is written.

Both commands are offline and free. Their output and errors hold counts, IDs, checks, and hashes, never text. The calibration of 30–50 cases by a second bilingual reviewer is not built yet.
```

Check: `make docs-check` passes.

## Step 11 — Run the gates and break the code on purpose

**No coding in this step.**

This step proves the tests can see the failures they claim to catch. Make each break in turn, run the test file with `PYTHONDONTWRITEBYTECODE=1` (so Python cannot reuse old bytecode), confirm the named test fails, then undo the break.

| Break (in `evaluation_review.py`) | Test that must fail |
|---|---|
| `return all(self.verdicts[check] is Verdict.PASS for check in Check)` → `any(` instead of `all(` | `test_an_entry_is_kept_only_when_every_check_passes` |
| `if loaded.sha256 != entry.draft_sha256:` → `if False:` in `select_cases` | `test_a_changed_draft_starts_again_from_todo` |
| delete `_check_visibility(case, group_of)` in `select_cases` | `test_evidence_the_reader_contradicts_is_refused` |
| delete `_check_shared_evidence(cases)` in `select_cases` | `test_two_families_expecting_one_chunk_are_refused` |
| `_make_folders(folder, log.parent)` → `_make_folders(folder)` | `test_a_release_makes_the_folders_it_needs` |
| `if path.exists() or path.is_symlink():` → `if False:` in `release_dataset` | `test_a_released_version_is_never_replaced` |
| `if labels != (item.query_class, item.kind, item.answerability):` → `if False:` | `test_a_hand_edited_draft_is_refused` |

Each row was checked while preparing this lesson: the named test, and sometimes one or two more in the same group, failed.

Then run the gates: `make format-check`, `make lint`, `make typecheck`, `make test-unit`, `make docs-check`, `git diff --check`, and `pre-commit run --files` on every new and changed file (add new files with `git add -N` first so the hooks see them). No integration test is needed: nothing here touches PostgreSQL or Redis.

Write the evidence file `docs/evidence/M10-T05-run-human-case-verification.md` with: the invariant, expected failure, and owners from Step 1; what changed; the review counts (kept, dropped by check, still to review); the release output and the release log's hash; the replay run; the breaks; the gates; and the known limits. Counts, IDs, and hashes only, never a Question or claim.

## Completion checklist

- [ ] `src/knowledge_service/evaluation_review.py` and `scripts/review_candidate_cases.py` exist; ruff and pyright report nothing.
- [ ] `make eval-review` and `make eval-release` are in the `Makefile` and its `.PHONY` line.
- [ ] `tests/test_evaluation_review.py` passes: 60 passed.
- [ ] You reviewed every draft of your public-corpus run, each with six explicit answers.
- [ ] `make eval-release` released version 1, and running it again printed `unchanged`.
- [ ] `datasets/evaluation/public-corpus-cases.releases.json` is ready to commit; nothing under `datasets/private/` shows in `git status`.
- [ ] Every deliberate break was caught by its test.
- [ ] `docs/evaluation.md` has the "Human verification" section, and `make docs-check` passes.
- [ ] The evidence file holds counts, IDs, and hashes only.
- [ ] Full gates pass: format, lint, types, unit tests, docs, hooks.

When you are done, share your implementation, your review counts, or any error, and I will review it.

## Reflection questions

1. Think of one draft you passed in Step 10. Which of the six checks took you longest, and what did you look at to decide it?
2. You fix a typo in a Question directly in the run file after reviewing it. What do `make eval-release` and then `make eval-review` each do, and why is that the safe behaviour?
3. A teammate wants to choose by hand which cases go into `test` "so it has a good mix". What could go wrong in version 1, and what could go wrong in version 3?
4. Two kept drafts ask about the same Chunk, one in English and one in Ukrainian, and you gave them different families. What does the release do, and how would tuning on one of them inflate the score of the other if the release allowed it?
5. Your permission case passed review. Then someone moves its page to the public section of the access map and imports the corpus again. What happens at the next release, and which part of the code notices?
6. What would show this design is wrong? For example: what would you conclude if, after a month of releases, the `test` split's scores kept rising while users saw no improvement, or if most reviewers passed all six checks within ten seconds per draft?
