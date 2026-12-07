# M10-T03 — Snapshot a public technical corpus

Task: [M10-T03 — Snapshot a public technical corpus](../curriculum/milestones/M10-evaluation-and-observability/M10-T03-snapshot-a-public-technical-corpus.md)

Українська версія: [M10-T03-snapshot-a-public-technical-corpus.uk.md](M10-T03-snapshot-a-public-technical-corpus.uk.md)

## What you will do

M10-T02 gave the evaluation a Ukrainian corpus, but every page in it is private and about banking. This lesson adds a second corpus that anyone can rebuild: real software documentation in English and Ukrainian, under a license that allows it. You will choose 22 pages of the Kubernetes documentation, pin each one by its exact bytes at one Git commit, and write a fetch command that rebuilds exactly those 44 files on any machine.

A concrete example. A teammate clones the repository next month and runs `make public-corpus`:

```text
snapshot verified: 44 Documents, 45 downloaded, 0 already present
```

They now have the same 44 pages you had, byte for byte, plus the license text and an attribution file. They run it again and see `0 downloaded, 45 already present`, with no network request at all. If GitHub ever served one different byte for a pinned file, the command would stop with `ChangedFile: kubernetes/uk/concepts/overview/components.md: the download differs from the manifest` and write nothing for that file.

This lesson includes coding. Steps 3, 4, and 5 write the module, its tests, and the command. Steps 1 and 2 are reading and choosing pages, Step 6 creates the manifest and runs the fetch, and Step 7 runs the checks and breaks them on purpose.

| What the task asks | Where it is done |
|---|---|
| State the invariant, the expected failure, and who owns retries and authorization | Step 1; blocks 3, 4, and 5 below |
| English/Ukrainian software documentation with a clear license | Block 1; Step 2 (`selection.json`) |
| A reproducible acquisition manifest | Block 2; Steps 3 and 6 (`build_manifest`, `manifest.json`) |
| Avoid copying prohibited material | Block 6; Step 3 (license and path rules) |
| A checksum-based fetch rebuilds the snapshot and the license inventory | Blocks 3 and 5; Steps 3 and 6 (`fetch_snapshot`, `ATTRIBUTION.md`) |
| Success, boundary, and typed failure tests | Step 4 |
| External calls bounded; replay and cancellation explicit | Blocks 4 and 5 |
| Versioned, redacted artifacts; documentation updated | Step 6 |
| What would falsify the design | Reflection question 6 |

Terms you will need:

- **Snapshot**: a fixed copy of some files as they were at one moment. Ours is 44 Markdown pages and one license file.
- **Commit hash**: the 40-character name Git gives one exact state of a repository, such as `ee8a16e892f40c5da58832f70c85c5cc31f852ca`. Unlike a branch name such as `main`, it never points anywhere else.
- **Manifest**: a committed JSON file listing every pinned file with its size and SHA-256, never its text. Like a packing list: "box 7, 3.2 kg, seal #A91".
- **SHA-256**: a 64-character fingerprint of some bytes. Change one byte and the fingerprint changes completely.
- **License inventory**: the list of licenses the corpus uses, each with its file and that file's fingerprint, plus which license every Document is under. Here it is the `licenses` part of the manifest.
- **SPDX ID**: the standard short name of a license, such as `CC-BY-4.0` for Creative Commons Attribution 4.0.
- **Atomic write**: writing a file so that its name shows either the old content or all of the new content, never half. We write to a temporary name, then rename.

## Before you begin

Each block below is one decision the code depends on: the situation, what goes wrong without the decision, and what we do instead. All numbers come from running the finished code on 6 December 2026.

### 1. Why the Kubernetes documentation

**The situation.** M10 needs English pages next to the Ukrainian ones, so later Evaluation Cases can ask in one language and find evidence in the other. The pages must be technical, must have a clear license, and must be good enough to ask real questions about.

**What we found.** The Kubernetes website repository, `kubernetes/website` on GitHub, keeps every page in English under `content/en/docs/`. A volunteer team translates pages into Ukrainian under `content/uk/docs/`, at the same path. At the pinned commit, 596 Ukrainian pages have an English page at the same path. The whole repository is under one license, Creative Commons Attribution 4.0 (`CC-BY-4.0`), stated in its `LICENSE` file.

**The hidden basic fact.** CC BY 4.0 lets anyone copy and adapt the text, including commercially, on one condition: credit the authors, name the license, link to it, and say whether you changed anything. That is why our snapshot carries an `ATTRIBUTION.md` file.

**What we chose.** 22 concept pages, each taken in both languages, so 44 Documents. They cover Pods, workloads, configuration, security, networking, storage, scheduling, and tracing, from 2.4 KB to 29 KB each. English totals 216 KB and Ukrainian 340 KB; Cyrillic letters take two bytes each in UTF-8, so the same text is longer in bytes.

Analogy: a bilingual phrasebook, with the same page number in both halves.

### 2. Pin a commit, commit the fingerprints, fetch the text

**The situation.** M10-T11 will run Evaluation Cases against this corpus. A case says "the answer is in `kubernetes/uk/concepts/workloads/pods/init-containers.md`, under this heading". That is only true for one version of that page.

**What happens if we fetch from `main`.** The translators change pages every week:

| Moment | You | GitHub `main` | Your teammate |
|---|---|---|---|
| 6 Dec | fetch `main`, write cases against the init-containers page | page version A | — |
| 20 Dec | — | a translator rewrites the page's second section | — |
| 3 Jan | — | page version B | fetches `main`, runs the cases |
| 3 Jan | — | — | a case fails: its heading is gone. Is the system worse, or the page different? Nobody can tell. |

**The hidden basic fact.** A branch name is a moving pointer. A commit hash names one exact state forever, because Git computes it from the content itself. GitHub serves any file at any commit from `https://raw.githubusercontent.com/<owner>/<repo>/<commit>/<path>`. Asking with the commit hash, not `main`, gives the same bytes in January as in December.

**Why the text stays out of Git.** The license would allow committing the pages. We still commit only the fingerprints, for three reasons. The manifest is the proof, and 650 KB of other people's text adds nothing to it. A committed copy would have to carry the attribution in this repository forever. And it keeps the same shape as M10-T02: data outside Git, proof inside.

**The fix, was and became.**

Before: nothing; you would copy pages by hand.

After:

```text
datasets/public-corpus/selection.json   committed, written by you: repository, commit, license, pages
datasets/public-corpus/manifest.json    committed, written by make public-corpus-manifest: + size and SHA-256 of every file
datasets/external/public-corpus/        Git-ignored, written by make public-corpus: the 44 pages, LICENSE, ATTRIBUTION.md
```

Analogy: a library call number. It names one edition of one book; anyone can fetch the same edition with it.

### 3. Check the bytes before writing; write so a half file never has the name

**The situation.** The fetch downloads 45 files one after another. Two things can go wrong. A download can bring wrong bytes. Or you can press Ctrl+C, or the network can drop, in the middle of one file.

**What happens with a naive fetch** (write each response straight to its file):

| Moment | Fetch | File on disk |
|---|---|---|
| 10:00:00 | starts the 30th file, writes as bytes arrive | `uk/.../ingress.md`: 4 KB of 12 KB |
| 10:00:01 | you press Ctrl+C | 4 KB, under the real name |
| 10:05 | next fetch: "the file exists, skip it" | still 4 KB; every later run uses half a page |

**The hidden basic fact.** A file is visible under its name from the moment you open it for writing. A rename within one file system is atomic: a reader sees the old name, or the new file complete, never in between. So we download into memory, compare size and SHA-256 with the manifest, write the bytes to one temporary file `.partial`, and only then rename it to the real name.

**What we do now:**

| Situation | What the fetch does |
|---|---|
| File present and matching | keeps it, downloads nothing |
| File missing, edited, or a symbolic link | downloads it, checks it, replaces it |
| Download differs from the manifest | raises `ChangedFile`, writes nothing for that file |
| Interrupted mid-download | nothing is on disk yet, because the bytes are still in memory |
| Interrupted while writing | `.partial` may stay; the next fetch deletes it first |
| A file the manifest does not list | raises `UnexpectedFile` before any download |

Why refuse an unlisted file instead of deleting it: the folder might hold your notes. The fetch never deletes a file it did not create. The only file it removes is its own `.partial`.

Before and after, in code:

```python
local.write_bytes(response.content)          # before: unchecked, visible half-written

if len(content) != pinned.size_bytes or _sha256(content) != pinned.sha256:
    raise ChangedFile(pinned.document, "the download differs from the manifest")
_write(target, pinned.local_path, content)   # after: checked, then .partial + rename
```

Analogy: a parcel locker. The courier places the parcel and the door closes; you never see a half-delivered parcel in your box.

### 4. Bound every external call

**The situation.** This is the first M10 code that talks to the internet. The task asks that external calls are bounded: a fetch must never hang forever, read an unbounded body, or end up somewhere else.

**What each bound stops:**

| Bound | Without it |
|---|---|
| One host, built from the pinned repository and commit | a manifest edit could make the command download from any address |
| No redirects followed | a reply `301 Location: https://elsewhere/...` would send the request to another host |
| Never read more than the pinned size | a broken or hostile server could stream gigabytes into memory |
| `Accept-Encoding: identity`, and any compressed reply refused | see the hidden fact below |
| 10-second connect, 30-second read timeout | a silent server would hold the command forever |
| 120-second deadline for the whole download | a server sending one byte every 29 seconds would never hit the read timeout |
| At most 200 Documents, each at most 1,000,000 bytes | a mistyped selection could fetch the whole site |

**The hidden basic fact.** HTTP can compress a body with gzip. The client then unpacks it, and a few kilobytes on the wire can unpack to many megabytes in one step. Our size limit counts the bytes after unpacking, so one small compressed piece could still become one huge piece in memory before the limit sees it. We ask for an uncompressed body (`identity`) and refuse any reply that is compressed anyway. Then the bytes on the wire are exactly the bytes we count and hash.

**How bad it is here.** GitHub is trustworthy, so today the harm is small. The bounds matter because the manifest is a file anyone could edit in a pull request, and because later M10 tasks copy this pattern for model calls.

The bound is enforced while reading, not after:

```python
async for piece in response.aiter_bytes():
    body += piece
    if len(body) > limit:
        raise ChangedFile(document, "is larger than the manifest says")
```

Analogy: a cash machine that gives at most the amount on your card, counted note by note, not after the money has left.

### 5. Replay, cancellation, and who retries

**The situation.** The task asks who owns retries, and what happens on replay (running again) and cancellation (stopping midway).

**What happens on an interrupted run and a rerun**, from the real test `test_an_interrupted_fetch_resumes_where_it_stopped`:

| Moment | Fetch | Folder |
|---|---|---|
| run 1 | downloads `LICENSE`, then the English `components.md` | 2 files |
| run 1 | the English `init-containers.md` gets HTTP 503 | 2 files, no `.partial` |
| run 1 | raises `FetchFailed: kubernetes/en/concepts/workloads/pods/init-containers.md: HTTP status 503` | 2 files, no `ATTRIBUTION.md` |
| run 2 | keeps the 2 files that match, downloads the other 3, writes `ATTRIBUTION.md` | complete; `check_snapshot` passes |

The report of run 2 is 3 downloaded and 2 reused. The files are fetched in a fixed order: the license first, then the Documents sorted by name, so all English pages come before the Ukrainian ones.

**The hidden basic fact.** The fetch has no state of its own. The folder is the state, and the manifest says what the folder must become. So a rerun after any failure simply does the remaining work. That is why nothing in the module retries: the person running `make public-corpus` is the retry owner, and running it again is the retry. An automatic retry loop would only hide a failure that a person should see, such as a moved commit or a changed file.

**Authorization.** The corpus is public. Every Document is readable by anyone, so this lesson grants nothing and needs no Authorization Context. When M10-T11 ingests it, its Source will be public, like the add-on's `public/` folder in M10-T02.

Analogy: a shopping list with ticks. If you are interrupted, you come back and buy only what has no tick yet.

### 6. Copy only what the license covers

**The situation.** The task says to avoid copying prohibited material. The Kubernetes repository holds more than pages: logos, images, site templates, scripts.

**The hidden basic fact.** CC BY 4.0 licenses the copyright in the text, and it says so about the rest in section 2(b)(2): "Patent and trademark rights are not licensed under this Public License." The Kubernetes logo is a trademark, so a CC BY license on the repository does not let us reuse it. Site templates and scripts are not documentation, and we do not need them.

**What the code enforces:**

| Rule | Where | What it refuses |
|---|---|---|
| The license must be on `APPROVED_LICENSES`, today only `CC-BY-4.0` | `_license` | a selection or manifest naming `CC-BY-NC-4.0`, `CC-BY-SA-4.0`, or anything else |
| A page is a lowercase path ending in `.md`, without dots before it | `_PAGE` | `images/logo.png`, `../../LICENSE.md`, `/etc/passwd.md` |
| A page is always fetched from `content/en/docs/` or `content/uk/docs/` | `page_file` | any other folder of the repository |
| Every Document names the inventory's license | `_pinned_document` | a Document entry naming another license |

Adding a license to `APPROVED_LICENSES` is a code change, so it goes through review. Why not allow `CC-BY-SA-4.0`: its "share alike" condition would apply to adapted text, such as Evaluation Cases quoting a page, and that needs a decision first.

Analogy: a guest list at the door. Only names on the list enter, and adding a name needs the host.

### 7. A page pair is not a guaranteed translation

**The situation.** A later case might ask in Ukrainian about the init-containers page and expect the English page as evidence.

**The hidden basic fact.** The Ukrainian pages are translated by volunteers and updated on their own schedule. Nothing in the repository records which English revision a Ukrainian page translates. A pair shares a path, not necessarily every sentence.

**What we do now.** The manifest records the `page` both files share, so pairs are easy to find. A cross-language case written in M10-T04 must check its claim in both files, not assume one from the other. The Ukrainian pages also write the apostrophe as `ʼ` (U+02BC, a letter-like apostrophe), as in `Podʼі`; word search must treat it as part of the word. The init-containers page alone has 30 of them.

### 8. Hostile input gets a typed, quiet refusal

An independent review attacked the prototype with 20,000 randomly broken manifests, 800 hostile folder states, and 1,500 random server replies. Nothing wrote outside the snapshot folder, kept wrong bytes, read far past a limit, or put page text in an error. It did find five breaks, each now fixed with a test that failed before the fix:

- **A credit line with a broken character.** JSON can spell a lone surrogate (`"\ud800"`), a value UTF-8 cannot hold. The selection accepted it, and the fetch then crashed with an untyped `UnicodeEncodeError` while writing `ATTRIBUTION.md`. A `\r` in the credit also slipped past the one-line rule and injected a Markdown heading. Now the credit must be printable text of at most 300 characters (`str.isprintable()` is false for both).
- **Deeply nested JSON.** A manifest of 300,000 `[` crashed the JSON reader with `RecursionError`. Now it is `InvalidPublicCorpus`.
- **Odd folder states.** A folder named `.partial`, a target that is a file, or a file you cannot read each crashed with a raw `OSError`. Now the first two are refused with `InvalidPublicCorpus`, and an unreadable file counts as not matching, so the fetch replaces it.
- **Names that differ only in case.** macOS treats `EN` and `en`, or `attribution.md` and `ATTRIBUTION.md`, as the same name. A license file called `EN` made every fetch fail. Now the reserved names are compared ignoring case.
- **Smaller gaps.** A file hidden in a folder you cannot read passed the check, because listing quietly skipped that folder; listing now refuses it. `"manifest_version": true` was accepted, because `True == 1` in Python. An empty page was written by the builder but refused by the loader; the builder now refuses it. The read timeout did not limit a trickling download; the 120-second deadline does.

The deliberate break in Step 7 also showed something useful. With the byte check removed, a changed file is written, but the final `check_snapshot` still fails the run. The tests that say "nothing written" are the ones that catch the break.

### Known limits

- **Hugo markup stays in the text.** The pages contain front matter and shortcodes such as `{{< glossary_tooltip text="Pod" term_id="pod" >}}`. The snapshot keeps the exact bytes. Turning them into clean Documents belongs to ingestion, when M10-T11 imports the corpus.
- **Only one source layout.** The module knows the `content/<language>/docs/` layout of one repository. A second public source would need its own path rule and its own inventory entry.
- **Only on GitHub.** If GitHub removed the repository or the commit, the manifest would still prove what the files were, but nobody could rebuild them. A copy elsewhere would fix that if it ever matters.
- **Downloads are sequential.** 45 files took 1.3 seconds. A corpus of hundreds of files would want limited parallel downloads.
- **Page bytes in a traceback's variables.** Error messages never hold page text, but the variables of the failing function do. An error reporter that records local variables would capture them. Nothing in this project does that today.
- **Empty folders pass.** An extra empty folder in the snapshot is not refused; it holds no file, so nothing can be read from it.

## Step 1 — Read and predict

**No coding in this step.**

This step connects the lesson to what M10-T01 and M10-T02 already built, before you write anything.

Read these first:

- `src/knowledge_service/evaluation_corpus.py`, `build_manifest` and `manifest_text`: the private corpus's manifest. Yours follows the same idea, sorted keys and ASCII, so the same input gives the same bytes.
- `src/knowledge_service/evaluation_datasets.py`, `EvidenceReference`: an Evaluation Case names evidence by a corpus path. `kubernetes/uk/concepts/overview/components.md` must fit its path rule.
- The tree of the repository at the pinned commit: https://github.com/kubernetes/website/tree/ee8a16e892f40c5da58832f70c85c5cc31f852ca/content/uk/docs/concepts

Then write down, in your own words, before editing:

1. **The invariant:** the snapshot folder holds exactly the files the manifest lists, each with exactly the pinned bytes, and nothing that the license inventory does not cover.
2. **The expected failure:** a download that differs, a missing file, an unlisted file, or a network failure, each raised as a typed error naming the file.
3. **The owners:** the person running the command owns retries; the corpus is public, so there is no authorization to enforce.

**Check.** Predict, then verify in Step 6: how many requests does the second `make public-corpus` make? (Zero.)

## Step 2 — Write the selection

**No coding in this step.** You write one data file.

This step records your choice: which repository, which commit, which license, and which pages. Everything else is computed from it.

Create `datasets/public-corpus/selection.json`:

```json
{
  "corpus": "kubernetes-docs-en-uk",
  "repository": "https://github.com/kubernetes/website",
  "commit": "ee8a16e892f40c5da58832f70c85c5cc31f852ca",
  "license": {
    "license": "CC-BY-4.0",
    "file": "LICENSE",
    "attribution": "Kubernetes Documentation by The Kubernetes Authors, licensed under CC BY 4.0 (https://kubernetes.io/docs/)."
  },
  "pages": [
    "concepts/architecture/leases.md",
    "concepts/cluster-administration/system-traces.md",
    "concepts/configuration/configmap.md",
    "concepts/overview/components.md",
    "concepts/overview/working-with-objects/labels.md",
    "concepts/overview/working-with-objects/namespaces.md",
    "concepts/policy/limit-range.md",
    "concepts/scheduling-eviction/kube-scheduler.md",
    "concepts/scheduling-eviction/taint-and-toleration.md",
    "concepts/security/pod-security-admission.md",
    "concepts/security/rbac-good-practices.md",
    "concepts/security/secrets-good-practices.md",
    "concepts/services-networking/dns-pod-service.md",
    "concepts/services-networking/endpoint-slices.md",
    "concepts/services-networking/service-traffic-policy.md",
    "concepts/storage/dynamic-provisioning.md",
    "concepts/storage/ephemeral-volumes.md",
    "concepts/workloads/controllers/cron-jobs.md",
    "concepts/workloads/controllers/daemonset.md",
    "concepts/workloads/pods/init-containers.md",
    "concepts/workloads/pods/pod-qos.md",
    "concepts/workloads/pods/sidecar-containers.md"
  ]
}
```

What each field means:

| Field | What it holds |
|---|---|
| `corpus` | the corpus name, lowercase words joined by hyphens |
| `repository` | the GitHub repository, as `https://github.com/<owner>/<name>` |
| `commit` | the full 40-character commit hash, never a branch name |
| `license` | the SPDX ID, the license file's name at the top of the repository, and the one-line credit |
| `pages` | paths under `content/<language>/docs/`; each is taken in English and Ukrainian |

**Check.** Open two of the pages at the pinned commit in your browser, in both languages, and confirm they exist. For example: https://github.com/kubernetes/website/blob/ee8a16e892f40c5da58832f70c85c5cc31f852ca/content/uk/docs/concepts/workloads/pods/init-containers.md

## Step 3 — Write the module

**Coding step.**

**In plain words.** This file is the corpus's whole logic. It reads the selection you wrote and, once, downloads each chosen page to record its size and fingerprint in a manifest. After that it can rebuild the folder of pages from the manifest alone, keeping a page only if it matches, and it can check that folder without the network. It refuses any license or path that is not approved, and every failure names the file.

What the file holds:

| Part | What it does |
|---|---|
| Errors | `InvalidPublicCorpus` for broken rules; `UnapprovedLicense`; `ChangedFile`, `MissingFile`, `UnexpectedFile` naming one file; `FetchFailed` for a download that did not return the file |
| `load_selection` | reads and checks `selection.json` |
| `build_manifest` | downloads every selected file once, records size and SHA-256 |
| `manifest_text` | the manifest's one spelling: sorted keys, ASCII, one final newline |
| `load_manifest` | reads and checks the manifest; every value that becomes a URL or a path is checked here |
| `fetch_snapshot` | makes the folder match the manifest, downloading only what is missing or wrong |
| `check_snapshot` | the same check without the network |
| `attribution_text` | the credit the license asks for, with the source of every file |
| `_download` | one bounded GET: no redirect, no compression, size limit while reading, a deadline for the whole download |
| `_listed`, `_bytes` | list the folder and read a file, turning every file-system problem into a typed refusal or "does not match" |
| `_write` | the atomic write through `.partial` |

Create `src/knowledge_service/evaluation_public_corpus.py`:

```python
"""The public evaluation corpus: Kubernetes documentation in English and Ukrainian.

The Kubernetes website repository holds every documentation page in English
under `content/en/docs/` and many of them translated under `content/uk/docs/`,
all under one license (CC BY 4.0). This module pins a chosen set of those
pages at one Git commit and rebuilds exactly that set on any machine.

Two committed files describe the corpus, in `datasets/public-corpus/`:

- `selection.json`, written by a person: the repository, the commit, the
  license terms, and the pages chosen. Each page is taken in both languages.
- `manifest.json`, written by `build_manifest`: the same choice plus the
  size and SHA-256 of every file, the license file included. It is the
  license inventory: every Document names its license, and every license
  names its file and that file's hash.

The page text itself is never committed. `fetch_snapshot` downloads it into a
Git-ignored folder and keeps a file only when its bytes match the manifest.

What a caller can rely on:

- **Only approved material.** A license outside `APPROVED_LICENSES` is
  refused, and only Markdown pages under `content/en/docs/` and
  `content/uk/docs/` can be named. Images, logos, site code, and examples
  can never be fetched.
- **Exact bytes.** A file is written only after its size and SHA-256 equal
  the manifest's. A file that differs raises `ChangedFile` and writes nothing.
- **Bounded calls.** One host, one commit, no redirects, no compressed
  bodies, a timeout per read and a deadline per download, and never more
  bytes read than the manifest allows (`MAX_FILE_BYTES` while building it).
- **Safe to repeat.** A file that already matches is not downloaded again,
  and a file appears under its name only once complete. An interrupted fetch
  leaves verified files and at most one partial file, which the next fetch
  removes. Nothing here retries: running the fetch again is the retry.
- **Quiet.** Errors name Document IDs and field names, never page text.
"""

import asyncio
import contextlib
import hashlib
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

MANIFEST_VERSION = 1
APPROVED_LICENSES = frozenset({"CC-BY-4.0"})
LANGUAGES = ("en", "uk")
DOCUMENT_PREFIX = "kubernetes"
MAX_DOCUMENTS = 200
MAX_FILE_BYTES = 1_000_000
REQUEST_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
# The most one download may take in all, however slowly bytes trickle in.
REQUEST_DEADLINE_SECONDS = 120.0
MAX_ATTRIBUTION_CHARACTERS = 300
ATTRIBUTION_FILE = "ATTRIBUTION.md"
PARTIAL_FILE = ".partial"

_REPOSITORY = re.compile(r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_-]+)")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
# A page path under `docs/`: lowercase segments, no dots before `.md`.
_PAGE = re.compile(r"(?:[a-z0-9_][a-z0-9_-]*/)*[a-z0-9_][a-z0-9_-]*\.md")
# A top-level file name, such as `LICENSE`.
_LICENSE_FILE = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9]+)?")
_CORPUS = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# Names in the snapshot folder that the license file must not take.
_RESERVED = (ATTRIBUTION_FILE, PARTIAL_FILE, *LANGUAGES)


class InvalidPublicCorpus(ValueError):
    """The selection, the manifest, or the snapshot folder breaks a rule."""


class UnapprovedLicense(InvalidPublicCorpus):
    """The selection or the manifest names a license nobody approved."""


class SnapshotMismatch(InvalidPublicCorpus):
    """The snapshot differs from the manifest at one file."""

    def __init__(self, document: str, detail: str) -> None:
        super().__init__(f"{document}: {detail}")
        self.document = document


class ChangedFile(SnapshotMismatch):
    """A file's bytes differ from its pinned size or SHA-256."""


class MissingFile(SnapshotMismatch):
    """The manifest lists a file the snapshot folder does not have."""


class UnexpectedFile(SnapshotMismatch):
    """The snapshot folder has a file the manifest does not list."""


class FetchFailed(Exception):
    """A download did not return the file: a status, a timeout, a refusal."""

    def __init__(self, document: str, detail: str) -> None:
        super().__init__(f"{document}: {detail}")
        self.document = document


@dataclass(frozen=True, slots=True)
class LicenseTerms:
    """One license: its SPDX ID, its file in the repository, how to credit."""

    license_id: str
    file: str
    attribution: str


@dataclass(frozen=True, slots=True)
class Selection:
    """What a person chose: a repository, a commit, a license, and pages."""

    corpus: str
    repository: str
    commit: str
    license: LicenseTerms
    pages: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PinnedFile:
    """One file of the snapshot with its pinned size and hash.

    `document` is what an Evaluation Case names it by, `source_path` its
    path in the repository, and `local_path` its path in the snapshot folder.
    """

    document: str
    source_path: str
    local_path: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class Manifest:
    """The pinned snapshot: where it comes from and every file in it."""

    corpus: str
    repository: str
    commit: str
    license: LicenseTerms
    license_file: PinnedFile
    documents: tuple[PinnedFile, ...]

    @property
    def files(self) -> tuple[PinnedFile, ...]:
        return (self.license_file, *self.documents)

    def url(self, pinned: PinnedFile) -> str:
        """The raw download address of one file at the pinned commit."""
        return raw_url(self.repository, self.commit, pinned.source_path)


@dataclass(frozen=True, slots=True)
class FetchReport:
    """How many files one fetch downloaded and how many it kept as they were."""

    downloaded: int
    reused: int


def raw_url(repository: str, commit: str, source_path: str) -> str:
    match = _REPOSITORY.fullmatch(repository)
    if match is None:
        raise InvalidPublicCorpus(
            "repository must be https://github.com/<owner>/<name>"
        )
    owner, name = match.groups()
    return f"https://raw.githubusercontent.com/{owner}/{name}/{commit}/{source_path}"


def page_file(language: str, page: str) -> tuple[str, str, str]:
    """A page's Document ID, repository path, and snapshot path."""
    return (
        f"{DOCUMENT_PREFIX}/{language}/{page}",
        f"content/{language}/docs/{page}",
        f"{language}/{page}",
    )


def load_selection(path: Path) -> Selection:
    """Read and check the selection a person wrote."""
    fields = _object(_read_json(path, "the selection"), "the selection")
    pages = fields.get("pages")
    if not isinstance(pages, list) or not pages:
        raise InvalidPublicCorpus("the selection needs a non-empty list of pages")
    chosen: list[str] = []
    for page in pages:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(page, str) or not _PAGE.fullmatch(page):
            raise InvalidPublicCorpus(
                "every page must be a lowercase path ending in .md"
            )
        chosen.append(page)
    if len(set(chosen)) != len(chosen):
        raise InvalidPublicCorpus("a page is selected twice")
    if len(chosen) * len(LANGUAGES) > MAX_DOCUMENTS:
        raise InvalidPublicCorpus(f"the selection is over {MAX_DOCUMENTS} Documents")
    return Selection(
        corpus=_corpus(fields.get("corpus")),
        repository=_repository(fields.get("repository")),
        commit=_commit(fields.get("commit")),
        license=_license(fields.get("license")),
        pages=tuple(sorted(chosen)),
    )


async def build_manifest(
    selection: Selection, client: httpx.AsyncClient
) -> dict[str, Any]:
    """Download every selected file once and record its size and hash.

    Run on purpose, when a person changes the selection; the result is
    reviewed and committed like code.
    """
    license_path = selection.license.file
    license_bytes = await _download(
        client,
        raw_url(selection.repository, selection.commit, license_path),
        limit=MAX_FILE_BYTES,
        document=license_path,
        pinned=False,
    )
    documents: list[dict[str, Any]] = []
    for page in selection.pages:
        for language in LANGUAGES:
            document, source_path, _ = page_file(language, page)
            content = await _download(
                client,
                raw_url(selection.repository, selection.commit, source_path),
                limit=MAX_FILE_BYTES,
                document=document,
                pinned=False,
            )
            documents.append(
                {
                    "document": document,
                    "language": language,
                    "page": page,
                    "license": selection.license.license_id,
                    "sha256": _sha256(content),
                    "size_bytes": len(content),
                }
            )
    return {
        "manifest_version": MANIFEST_VERSION,
        "corpus": selection.corpus,
        "repository": selection.repository,
        "commit": selection.commit,
        "licenses": [
            {
                "license": selection.license.license_id,
                "file": license_path,
                "attribution": selection.license.attribution,
                "sha256": _sha256(license_bytes),
                "size_bytes": len(license_bytes),
            }
        ],
        "documents": sorted(documents, key=lambda entry: entry["document"]),
    }


def manifest_text(manifest: Mapping[str, Any]) -> str:
    """The manifest's one canonical spelling: sorted keys, ASCII, one newline."""
    return json.dumps(manifest, ensure_ascii=True, indent=2, sort_keys=True) + "\n"


def load_manifest(path: Path) -> Manifest:
    """Read and check the committed manifest.

    Every value that becomes a URL or a file path is checked here, before
    any download or write: the manifest decides where bytes go.
    """
    fields = _object(_read_json(path, "the manifest"), "the manifest")
    version = fields.get("manifest_version")
    if type(version) is not int or version != MANIFEST_VERSION:
        raise InvalidPublicCorpus("the manifest's version is not supported")
    licenses = fields.get("licenses")
    if not isinstance(licenses, list) or len(licenses) != 1:  # pyright: ignore[reportUnknownArgumentType]
        raise InvalidPublicCorpus("the manifest must list exactly one license")
    entry = _object(licenses[0], "the license entry")  # pyright: ignore[reportUnknownArgumentType]
    terms = _license(
        {key: entry.get(key) for key in ("license", "file", "attribution")}
    )
    license_file = PinnedFile(
        document=terms.file,
        source_path=terms.file,
        local_path=terms.file,
        sha256=_hash(entry.get("sha256"), terms.file),
        size_bytes=_size(entry.get("size_bytes"), terms.file),
    )
    items = fields.get("documents")
    if not isinstance(items, list) or not items:
        raise InvalidPublicCorpus("the manifest needs a non-empty list of documents")
    if len(items) > MAX_DOCUMENTS:  # pyright: ignore[reportUnknownArgumentType]
        raise InvalidPublicCorpus(f"the manifest is over {MAX_DOCUMENTS} Documents")
    documents: list[PinnedFile] = []
    for item in items:  # pyright: ignore[reportUnknownVariableType]
        documents.append(_pinned_document(_object(item, "a document entry"), terms))  # pyright: ignore[reportUnknownArgumentType]
    names = [pinned.document for pinned in documents]
    if len(set(names)) != len(names):
        raise InvalidPublicCorpus("a Document is listed twice")
    return Manifest(
        corpus=_corpus(fields.get("corpus")),
        repository=_repository(fields.get("repository")),
        commit=_commit(fields.get("commit")),
        license=terms,
        license_file=license_file,
        documents=tuple(sorted(documents, key=lambda pinned: pinned.document)),
    )


def _pinned_document(entry: Mapping[str, Any], terms: LicenseTerms) -> PinnedFile:
    document = entry.get("document")
    name = (
        document if isinstance(document, str) and document.isascii() else "a document"
    )
    language, page = entry.get("language"), entry.get("page")
    if language not in LANGUAGES:
        raise InvalidPublicCorpus(
            f"{name}: language must be one of {', '.join(LANGUAGES)}"
        )
    if not isinstance(page, str) or not _PAGE.fullmatch(page):
        raise InvalidPublicCorpus(
            f"{name}: page must be a lowercase path ending in .md"
        )
    expected, source_path, local_path = page_file(str(language), page)
    if document != expected:
        raise InvalidPublicCorpus(f"{name}: document must be {expected}")
    if entry.get("license") != terms.license_id:
        raise InvalidPublicCorpus(f"{expected}: names no license of the inventory")
    return PinnedFile(
        document=expected,
        source_path=source_path,
        local_path=local_path,
        sha256=_hash(entry.get("sha256"), expected),
        size_bytes=_size(entry.get("size_bytes"), expected),
    )


async def fetch_snapshot(
    manifest: Manifest, target: Path, client: httpx.AsyncClient
) -> FetchReport:
    """Make `target` hold exactly the pinned files, downloading what is missing.

    Refuses a folder that holds a file the manifest does not list before any
    download. A file already matching is kept; any other is downloaded and
    replaced only when the download matches. Ends with `check_snapshot`.
    """
    _prepare(manifest, target)
    downloaded = reused = 0
    for pinned in manifest.files:
        local = target / pinned.local_path
        if _matches(local, pinned):
            reused += 1
            continue
        content = await _download(
            client,
            manifest.url(pinned),
            limit=pinned.size_bytes,
            document=pinned.document,
            pinned=True,
        )
        if len(content) != pinned.size_bytes or _sha256(content) != pinned.sha256:
            raise ChangedFile(pinned.document, "the download differs from the manifest")
        _write(target, pinned.local_path, content)
        downloaded += 1
    _write(target, ATTRIBUTION_FILE, attribution_text(manifest).encode())
    check_snapshot(manifest, target)
    return FetchReport(downloaded=downloaded, reused=reused)


def _prepare(manifest: Manifest, target: Path) -> None:
    """Create the folder, drop a partial file, and refuse unlisted files."""
    if target.is_symlink():
        raise InvalidPublicCorpus("the snapshot folder must not be a symbolic link")
    partial = target / PARTIAL_FILE
    try:
        target.mkdir(parents=True, exist_ok=True)
        if partial.is_dir() and not partial.is_symlink():
            raise InvalidPublicCorpus(f"{PARTIAL_FILE} is a folder")
        partial.unlink(missing_ok=True)
    except OSError:
        raise InvalidPublicCorpus("the snapshot folder cannot be prepared") from None
    _refuse_unexpected(manifest, target)


def check_snapshot(manifest: Manifest, target: Path) -> None:
    """Raise unless `target` holds exactly the pinned files and the attribution."""
    if target.is_symlink() or not target.is_dir():
        raise InvalidPublicCorpus("the snapshot folder does not exist")
    _refuse_unexpected(manifest, target)
    for pinned in manifest.files:
        local = target / pinned.local_path
        if not local.exists() and not local.is_symlink():
            raise MissingFile(pinned.document, "not in the snapshot folder")
        if not _matches(local, pinned):
            raise ChangedFile(pinned.document, "differs from the manifest")
    attribution = target / ATTRIBUTION_FILE
    if not attribution.exists() and not attribution.is_symlink():
        raise MissingFile(ATTRIBUTION_FILE, "not in the snapshot folder")
    if _bytes(attribution) != attribution_text(manifest).encode():
        raise ChangedFile(ATTRIBUTION_FILE, "differs from the manifest")


def attribution_text(manifest: Manifest) -> str:
    """The credit the license asks for, with the exact source of every file."""
    lines = [
        f"# {manifest.corpus}",
        "",
        manifest.license.attribution,
        "",
        f"- License: {manifest.license.license_id},"
        f" full text in `{manifest.license.file}`",
        f"- Source: {manifest.repository} at commit {manifest.commit}",
        "- Changes: none; every file is the exact bytes of that commit",
        "",
        "## Files",
        "",
    ]
    lines += [
        f"- `{pinned.local_path}` from `{pinned.source_path}`"
        for pinned in manifest.documents
    ]
    return "\n".join(lines) + "\n"


def _refuse_unexpected(manifest: Manifest, target: Path) -> None:
    allowed = {pinned.local_path for pinned in manifest.files} | {ATTRIBUTION_FILE}
    for name in sorted(_listed(target)):
        if name not in allowed:
            shown = name if name.isascii() else "a file with a non-ASCII name"
            raise UnexpectedFile(shown, "is not listed by the manifest")


def _listed(target: Path) -> Iterator[str]:
    """Every entry under `target` that is not a real folder, as a relative path.

    A folder that cannot be read raises instead of being skipped, so a file
    hidden inside it cannot pass the check.
    """

    def refuse(error: OSError) -> None:
        raise InvalidPublicCorpus("a folder of the snapshot cannot be listed") from None

    for folder, subfolders, files in target.walk(on_error=refuse):
        for name in subfolders:
            if (folder / name).is_symlink():
                yield (folder / name).relative_to(target).as_posix()
        for name in files:
            yield (folder / name).relative_to(target).as_posix()


def _matches(local: Path, pinned: PinnedFile) -> bool:
    """True when `local` is a regular file with exactly the pinned bytes."""
    content = _bytes(local)
    return (
        content is not None
        and len(content) == pinned.size_bytes
        and _sha256(content) == pinned.sha256
    )


def _bytes(local: Path) -> bytes | None:
    """A regular file's bytes, or None for a link, a folder, or an unreadable file."""
    try:
        if local.is_symlink() or not local.is_file():
            return None
        if local.stat().st_size > MAX_FILE_BYTES:
            return None
        return local.read_bytes()
    except OSError:
        return None


async def _download(
    client: httpx.AsyncClient, url: str, *, limit: int, document: str, pinned: bool
) -> bytes:
    """The body of one GET, refused past `limit` bytes.

    No redirect is followed and no compressed body accepted, so the bytes
    read are the bytes sent, and a small reply cannot expand into a large one.
    """
    body = bytearray()
    try:
        async with (
            asyncio.timeout(REQUEST_DEADLINE_SECONDS),
            client.stream(
                "GET",
                url,
                headers={"Accept-Encoding": "identity"},
                timeout=REQUEST_TIMEOUT,
                follow_redirects=False,
            ) as response,
        ):
            if response.status_code != 200:
                raise FetchFailed(document, f"HTTP status {response.status_code}")
            if response.headers.get("content-encoding", "identity") != "identity":
                raise FetchFailed(document, "the reply is compressed")
            async for piece in response.aiter_bytes():
                body += piece
                if len(body) > limit:
                    if pinned:
                        raise ChangedFile(document, "is larger than the manifest says")
                    raise FetchFailed(document, f"is over {limit} bytes")
    except httpx.HTTPError as error:
        raise FetchFailed(document, type(error).__name__) from None
    except TimeoutError:
        raise FetchFailed(document, "took longer than the deadline") from None
    if not body:
        raise FetchFailed(document, "is empty")
    return bytes(body)


def _write(target: Path, name: str, content: bytes) -> None:
    """Write `content` to `target/name` so the name only ever holds all of it."""
    partial = target / PARTIAL_FILE
    final = target / name
    try:
        final.parent.mkdir(parents=True, exist_ok=True)
        if final.is_symlink():
            final.unlink()
        partial.write_bytes(content)
        partial.replace(final)
    except OSError:
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)
        raise InvalidPublicCorpus(f"{name} cannot be written") from None


def _read_json(path: Path, name: str) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError, RecursionError:
        raise InvalidPublicCorpus(f"{name} cannot be read as JSON") from None


def _object(value: object, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvalidPublicCorpus(f"{name} must be an object")
    return value  # pyright: ignore[reportUnknownVariableType]


def _corpus(value: object) -> str:
    if not isinstance(value, str) or not _CORPUS.fullmatch(value):
        raise InvalidPublicCorpus("corpus must be lowercase words joined by hyphens")
    return value


def _repository(value: object) -> str:
    if not isinstance(value, str) or not _REPOSITORY.fullmatch(value):
        raise InvalidPublicCorpus(
            "repository must be https://github.com/<owner>/<name>"
        )
    return value


def _commit(value: object) -> str:
    if not isinstance(value, str) or not _COMMIT.fullmatch(value):
        raise InvalidPublicCorpus("commit must be a full 40-character commit hash")
    return value


def _license(value: object) -> LicenseTerms:
    fields = _object(value, "the license")
    license_id, file, attribution = (
        fields.get("license"),
        fields.get("file"),
        fields.get("attribution"),
    )
    if not isinstance(license_id, str) or license_id not in APPROVED_LICENSES:
        raise UnapprovedLicense("the license is not on the approved list")
    if not isinstance(file, str) or not _LICENSE_FILE.fullmatch(file):
        raise InvalidPublicCorpus("the license file must be a top-level file name")
    # Compared ignoring case: macOS treats `en` and `EN` as one name.
    if file.casefold() in {name.casefold() for name in _RESERVED}:
        raise InvalidPublicCorpus("the license file name is reserved")
    # `isprintable` is False for line breaks, control characters, and lone
    # surrogates, which UTF-8 cannot hold.
    if (
        not isinstance(attribution, str)
        or not attribution.strip()
        or not attribution.isprintable()
        or len(attribution) > MAX_ATTRIBUTION_CHARACTERS
    ):
        raise InvalidPublicCorpus("the attribution must be one line of printable text")
    return LicenseTerms(license_id=license_id, file=file, attribution=attribution)


def _hash(value: object, document: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise InvalidPublicCorpus(f"{document}: sha256 must be 64 lowercase hex digits")
    return value


def _size(value: object, document: str) -> int:
    if type(value) is not int or not 0 < value <= MAX_FILE_BYTES:
        raise InvalidPublicCorpus(
            f"{document}: size_bytes must be 1 to {MAX_FILE_BYTES}"
        )
    return value


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
```

A few lines worth understanding:

- `load_manifest` checks `page`, `language`, and `document` again, even though `build_manifest` wrote them. The manifest is a committed file anyone can edit in a pull request, and it decides which URL is called and where bytes are written.
- The attribution rule in `_license` uses `isprintable()`: it refuses line breaks, tabs, control characters, and lone surrogates in one check, so the credit can never break `ATTRIBUTION.md`.
- `_size` uses `type(value) is not int`, not `isinstance`. In Python `True` is an `int`, so `isinstance(True, int)` is true, and `"size_bytes": true` would pass as 1.
- `_prepare` and `_write` are ordinary functions called from the async code. The files are small and the command runs alone, so blocking the event loop for a moment does no harm here.
- `_download` is called with `pinned=False` while building the manifest, where any size up to `MAX_FILE_BYTES` is fine, and with `pinned=True` while fetching, where one byte more than pinned means the file changed.

**Check.** `uv run pyright src/knowledge_service/evaluation_public_corpus.py` reports 0 errors.

## Step 4 — Test the module

**Coding step.**

**In plain words.** These tests run the module against a fake GitHub that lives in memory, so they need no network and always give the same answer. They show that the right files are pinned in both languages, that a second fetch downloads nothing, and that every kind of bad reply or bad file gives a typed error naming the file. One more test, off by default, really downloads the committed manifest from GitHub.

What the tests cover:

| Group | Tests |
|---|---|
| Selection | pages sorted; unapproved license; paths outside the docs; short commit, wrong host, duplicate, too many, empty; a credit that is not one printable line; a license file named like a snapshot entry in any case; deeply nested JSON |
| Manifest | both languages pinned with correct hashes; same text twice; missing page named; broken entries refused; another version; an empty page; committed manifest agrees with committed selection |
| Fetch | full rebuild with attribution; second fetch makes no request; only the pinned commit is asked |
| Failures | changed file (same size, shorter, longer) not written; endless body stops at the limit; 404, 500, redirect, compressed reply; timeout; trickling body stops at the deadline; interrupted fetch resumes; leftover `.partial` removed |
| Folder state | edited or unreadable file downloaded again; symbolic link replaced, its target untouched; unlisted file refused before any request; `.partial` folder and file target refused; a file in an unreadable folder cannot pass; missing file named |
| Quiet | a marker planted in a page never appears in an error |
| Live | the committed manifest rebuilds from GitHub (`-m live`) |

The fake server is `Server`: a dictionary from repository path to bytes, served through `httpx.MockTransport`. It records every URL asked, so a test can prove "no request". Its `respond` hook replaces the reply for failure tests.

Create `tests/test_evaluation_public_corpus.py`:

```python
"""Tests for the public Kubernetes evaluation corpus (M10-T03).

The repository here is a dictionary served by `httpx.MockTransport`; no test
calls the network except the one marked `live`.
"""

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from knowledge_service import evaluation_public_corpus
from knowledge_service.evaluation_public_corpus import (
    ATTRIBUTION_FILE,
    MAX_DOCUMENTS,
    PARTIAL_FILE,
    ChangedFile,
    FetchFailed,
    InvalidPublicCorpus,
    Manifest,
    MissingFile,
    UnapprovedLicense,
    UnexpectedFile,
    build_manifest,
    check_snapshot,
    fetch_snapshot,
    load_manifest,
    load_selection,
    manifest_text,
)

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "0123456789abcdef0123456789abcdef01234567"
BASE = f"https://raw.githubusercontent.com/kubernetes/website/{COMMIT}/"
SELECTION: dict[str, Any] = {
    "corpus": "kubernetes-docs-en-uk",
    "repository": "https://github.com/kubernetes/website",
    "commit": COMMIT,
    "license": {
        "license": "CC-BY-4.0",
        "file": "LICENSE",
        "attribution": "Kubernetes Documentation by The Kubernetes Authors, CC BY 4.0.",
    },
    "pages": [
        "concepts/workloads/pods/init-containers.md",
        "concepts/overview/components.md",
    ],
}
MARKER = "MARKER-PAGE-TEXT-7f3a"


def _repository() -> dict[str, bytes]:
    return {
        "LICENSE": b"Attribution 4.0 International\n",
        "content/en/docs/concepts/overview/components.md": b"# Components\n",
        "content/uk/docs/concepts/overview/components.md": "# Компоненти\n".encode(),
        "content/en/docs/concepts/workloads/pods/init-containers.md": (
            f"# Init containers\n{MARKER}\n".encode()
        ),
        "content/uk/docs/concepts/workloads/pods/init-containers.md": (
            "# Init-контейнери\n".encode()
        ),
    }


class Server:
    """A fake raw.githubusercontent.com that records every request."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files
        self.requests: list[str] = []
        self.respond: Callable[[str], httpx.Response] | None = None

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        assert request.headers["accept-encoding"] == "identity"
        if self.respond is not None:
            return self.respond(url)
        if not url.startswith(BASE) or url[len(BASE) :] not in self.files:
            return httpx.Response(404)
        return httpx.Response(200, content=self.files[url[len(BASE) :]])

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))


def _write_json(path: Path, value: object) -> Path:
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


async def _manifest(tmp_path: Path, server: Server) -> Manifest:
    selection = load_selection(_write_json(tmp_path / "selection.json", SELECTION))
    async with server.client() as client:
        manifest = await build_manifest(selection, client)
    path = tmp_path / "manifest.json"
    path.write_text(manifest_text(manifest), encoding="utf-8")
    server.requests.clear()
    return load_manifest(path)


async def _fetch(manifest: Manifest, target: Path, server: Server) -> tuple[int, int]:
    async with server.client() as client:
        report = await fetch_snapshot(manifest, target, client)
    return report.downloaded, report.reused


# --- selection -------------------------------------------------------------


def test_selection_is_read_and_pages_sorted(tmp_path: Path) -> None:
    selection = load_selection(_write_json(tmp_path / "s.json", SELECTION))

    assert selection.pages == (
        "concepts/overview/components.md",
        "concepts/workloads/pods/init-containers.md",
    )
    assert selection.license.license_id == "CC-BY-4.0"


def test_selection_refuses_an_unapproved_license(tmp_path: Path) -> None:
    selection = {
        **SELECTION,
        "license": {**SELECTION["license"], "license": "CC-BY-NC-4.0"},
    }

    with pytest.raises(UnapprovedLicense):
        load_selection(_write_json(tmp_path / "s.json", selection))


@pytest.mark.parametrize(
    "page",
    [
        "../../../LICENSE.md",
        "concepts/../secret.md",
        "/etc/passwd.md",
        "images/logo.png",
        "concepts/Pods.md",
        "concepts/pods.md\n",
        "",
    ],
)
def test_selection_refuses_a_page_outside_the_docs(tmp_path: Path, page: str) -> None:
    selection = {**SELECTION, "pages": [page]}

    with pytest.raises(InvalidPublicCorpus, match="lowercase path"):
        load_selection(_write_json(tmp_path / "s.json", selection))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"commit": "main"}, "40-character"),
        ({"repository": "https://example.com/kubernetes/website"}, "github.com"),
        ({"pages": ["concepts/a.md", "concepts/a.md"]}, "twice"),
        ({"pages": [f"p{n}.md" for n in range(MAX_DOCUMENTS)]}, "over"),
        ({"pages": []}, "non-empty"),
    ],
)
def test_selection_refuses_a_broken_rule(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    with pytest.raises(InvalidPublicCorpus, match=message):
        load_selection(_write_json(tmp_path / "s.json", {**SELECTION, **change}))


@pytest.mark.parametrize(
    "attribution",
    ["Credit \ud800", "Credit\r# injected heading", "Credit\tTab", "x" * 301, "  "],
)
def test_selection_refuses_an_attribution_that_is_not_one_printable_line(
    tmp_path: Path, attribution: str
) -> None:
    selection = {
        **SELECTION,
        "license": {**SELECTION["license"], "attribution": attribution},
    }

    with pytest.raises(InvalidPublicCorpus, match="printable"):
        load_selection(_write_json(tmp_path / "s.json", selection))


@pytest.mark.parametrize(
    "file", ["attribution.md", "ATTRIBUTION.md", "EN", "Uk", ".partial"]
)
def test_selection_refuses_a_license_file_named_like_a_snapshot_entry(
    tmp_path: Path, file: str
) -> None:
    selection = {**SELECTION, "license": {**SELECTION["license"], "file": file}}

    with pytest.raises(InvalidPublicCorpus):
        load_selection(_write_json(tmp_path / "s.json", selection))


def test_deeply_nested_json_is_a_typed_refusal(tmp_path: Path) -> None:
    path = tmp_path / "deep.json"
    path.write_text("[" * 300_000 + "]" * 300_000, encoding="utf-8")

    with pytest.raises(InvalidPublicCorpus, match="JSON"):
        load_manifest(path)
    with pytest.raises(InvalidPublicCorpus, match="JSON"):
        load_selection(path)


# --- manifest --------------------------------------------------------------


async def test_manifest_pins_every_page_in_both_languages(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)

    assert [pinned.document for pinned in manifest.documents] == [
        "kubernetes/en/concepts/overview/components.md",
        "kubernetes/en/concepts/workloads/pods/init-containers.md",
        "kubernetes/uk/concepts/overview/components.md",
        "kubernetes/uk/concepts/workloads/pods/init-containers.md",
    ]
    content = _repository()["content/uk/docs/concepts/overview/components.md"]
    uk = manifest.documents[2]
    assert uk.sha256 == hashlib.sha256(content).hexdigest()
    assert uk.size_bytes == len(content)
    assert (
        manifest.license_file.sha256
        == hashlib.sha256(b"Attribution 4.0 International\n").hexdigest()
    )


async def test_manifest_text_is_the_same_for_the_same_repository(
    tmp_path: Path,
) -> None:
    selection = load_selection(_write_json(tmp_path / "s.json", SELECTION))
    texts: list[str] = []
    for _ in range(2):
        async with Server(_repository()).client() as client:
            texts.append(manifest_text(await build_manifest(selection, client)))

    assert texts[0] == texts[1]
    assert texts[0].isascii()
    assert MARKER not in texts[0]


async def test_building_a_manifest_refuses_a_missing_page(tmp_path: Path) -> None:
    files = _repository()
    del files["content/uk/docs/concepts/overview/components.md"]
    selection = load_selection(_write_json(tmp_path / "s.json", SELECTION))

    async with Server(files).client() as client:
        with pytest.raises(FetchFailed) as caught:
            await build_manifest(selection, client)

    assert caught.value.document == "kubernetes/uk/concepts/overview/components.md"
    assert "404" in str(caught.value)


def _entry_change(manifest: dict[str, Any], key: str, value: object) -> dict[str, Any]:
    first = {**manifest["documents"][0], key: value}
    return {**manifest, "documents": [first, *manifest["documents"][1:]]}


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("page", "../../../../etc/passwd.md", "lowercase path"),
        ("language", "ru", "language"),
        ("document", "kubernetes/en/other.md", "document must be"),
        ("license", "MIT", "no license of the inventory"),
        ("sha256", "ABC", "sha256"),
        ("size_bytes", True, "size_bytes"),
        ("size_bytes", 0, "size_bytes"),
    ],
)
async def test_manifest_refuses_an_entry_that_breaks_a_rule(
    tmp_path: Path, key: str, value: object, message: str
) -> None:
    await _manifest(tmp_path, Server(_repository()))
    recorded = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))

    with pytest.raises(InvalidPublicCorpus, match=message):
        load_manifest(
            _write_json(tmp_path / "bad.json", _entry_change(recorded, key, value))
        )


async def test_manifest_refuses_an_unapproved_license(tmp_path: Path) -> None:
    await _manifest(tmp_path, Server(_repository()))
    recorded = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    recorded["licenses"][0]["license"] = "CC-BY-SA-4.0"

    with pytest.raises(UnapprovedLicense):
        load_manifest(_write_json(tmp_path / "bad.json", recorded))


@pytest.mark.parametrize("version", [True, 1.0, "1", 2])
async def test_manifest_refuses_another_version(
    tmp_path: Path, version: object
) -> None:
    await _manifest(tmp_path, Server(_repository()))
    recorded = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))

    with pytest.raises(InvalidPublicCorpus, match="version"):
        load_manifest(
            _write_json(
                tmp_path / "bad.json", {**recorded, "manifest_version": version}
            )
        )


async def test_building_a_manifest_refuses_an_empty_page(tmp_path: Path) -> None:
    files = _repository()
    files["content/uk/docs/concepts/overview/components.md"] = b""
    selection = load_selection(_write_json(tmp_path / "s.json", SELECTION))

    async with Server(files).client() as client:
        with pytest.raises(FetchFailed, match="empty"):
            await build_manifest(selection, client)


def test_committed_manifest_matches_the_committed_selection() -> None:
    folder = ROOT / "datasets/public-corpus"
    selection = load_selection(folder / "selection.json")
    manifest = load_manifest(folder / "manifest.json")

    assert (manifest.corpus, manifest.repository, manifest.commit) == (
        selection.corpus,
        selection.repository,
        selection.commit,
    )
    assert manifest.license == selection.license
    assert sorted(pinned.document for pinned in manifest.documents) == sorted(
        f"kubernetes/{language}/{page}"
        for page in selection.pages
        for language in ("en", "uk")
    )
    text = (folder / "manifest.json").read_text(encoding="utf-8")
    assert manifest_text(json.loads(text)) == text


# --- fetch -----------------------------------------------------------------


async def test_fetch_rebuilds_the_snapshot_and_its_attribution(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"

    assert await _fetch(manifest, target, server) == (5, 0)

    assert (
        target / "uk/concepts/overview/components.md"
    ).read_bytes() == _repository()["content/uk/docs/concepts/overview/components.md"]
    assert (target / "LICENSE").read_bytes() == b"Attribution 4.0 International\n"
    attribution = (target / ATTRIBUTION_FILE).read_text(encoding="utf-8")
    assert COMMIT in attribution
    assert "CC-BY-4.0" in attribution
    assert "`uk/concepts/overview/components.md`" in attribution
    check_snapshot(manifest, target)


async def test_a_second_fetch_downloads_nothing(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    server.requests.clear()

    assert await _fetch(manifest, target, server) == (0, 5)
    assert server.requests == []


async def test_fetch_asks_only_for_the_pinned_commit(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    await _fetch(manifest, tmp_path / "snapshot", server)

    assert len(server.requests) == 5
    assert all(url.startswith(BASE) for url in server.requests)


# One letter swapped for another of the same size, one letter dropped, one added.
@pytest.mark.parametrize(
    "changed", ["# Компонента\n", "# Компонент\n", "# Компоненти!\n"]
)
async def test_a_changed_upstream_file_is_refused_and_not_written(
    tmp_path: Path, changed: str
) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    page = "content/uk/docs/concepts/overview/components.md"
    server.files[page] = changed.encode()
    target = tmp_path / "snapshot"

    with pytest.raises(ChangedFile) as caught:
        await _fetch(manifest, target, server)

    assert caught.value.document == "kubernetes/uk/concepts/overview/components.md"
    assert not (target / "uk/concepts/overview/components.md").exists()
    assert not (target / PARTIAL_FILE).exists()
    assert not (target / ATTRIBUTION_FILE).exists()


async def test_a_body_longer_than_pinned_stops_reading(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    sent = 0

    async def endless() -> AsyncIterator[bytes]:
        nonlocal sent
        while True:
            sent += 1024
            yield b"x" * 1024

    server.respond = lambda url: httpx.Response(200, content=endless())

    with pytest.raises(ChangedFile, match="larger"):
        await _fetch(manifest, tmp_path / "snapshot", server)

    assert sent <= manifest.license_file.size_bytes + 1024


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404),
        httpx.Response(500),
        httpx.Response(301, headers={"location": "https://example.com/LICENSE"}),
        httpx.Response(200, content=b"x", headers={"content-encoding": "gzip"}),
    ],
)
async def test_fetch_refuses_a_reply_that_is_not_the_file(
    tmp_path: Path, response: httpx.Response
) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    server.respond = lambda url: response

    with pytest.raises(FetchFailed) as caught:
        await _fetch(manifest, tmp_path / "snapshot", server)

    assert caught.value.document == "LICENSE"
    assert len(server.requests) == 1


async def test_a_timeout_is_a_typed_failure(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)

    def time_out(url: str) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    server.respond = time_out

    with pytest.raises(FetchFailed, match="ReadTimeout"):
        await _fetch(manifest, tmp_path / "snapshot", server)


async def test_a_trickling_download_stops_at_the_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    monkeypatch.setattr(evaluation_public_corpus, "REQUEST_DEADLINE_SECONDS", 0.2)

    async def trickle() -> AsyncIterator[bytes]:
        while True:
            await asyncio.sleep(0.05)
            yield b""

    server.respond = lambda url: httpx.Response(200, content=trickle())

    with pytest.raises(FetchFailed, match="deadline"):
        await _fetch(manifest, tmp_path / "snapshot", server)


async def test_an_interrupted_fetch_resumes_where_it_stopped(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    broken = BASE + "content/en/docs/concepts/workloads/pods/init-containers.md"
    server.respond = lambda url: (
        httpx.Response(503)
        if url == broken
        else httpx.Response(200, content=server.files[url[len(BASE) :]])
    )
    with pytest.raises(FetchFailed):
        await _fetch(manifest, target, server)
    assert not (target / PARTIAL_FILE).exists()
    server.respond = None
    server.requests.clear()

    assert await _fetch(manifest, target, server) == (3, 2)
    check_snapshot(manifest, target)


async def test_a_leftover_partial_file_is_removed(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    target.mkdir()
    (target / PARTIAL_FILE).write_bytes(b"half a page")

    await _fetch(manifest, target, server)

    assert not (target / PARTIAL_FILE).exists()


async def test_an_edited_local_file_is_downloaded_again(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    local = target / "en/concepts/overview/components.md"
    local.write_bytes(b"# Edited by hand\n")

    with pytest.raises(ChangedFile):
        check_snapshot(manifest, target)
    assert await _fetch(manifest, target, server) == (1, 4)
    assert local.read_bytes() == b"# Components\n"


async def test_a_symbolic_link_is_replaced_and_its_target_untouched(
    tmp_path: Path,
) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    outside = tmp_path / "outside.md"
    outside.write_bytes(b"# Components\n")
    local = target / "en/concepts/overview/components.md"
    local.unlink()
    local.symlink_to(outside)

    with pytest.raises(ChangedFile):
        check_snapshot(manifest, target)
    await _fetch(manifest, target, server)

    assert not local.is_symlink()
    assert outside.read_bytes() == b"# Components\n"


async def test_an_unlisted_file_is_refused_before_any_download(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    (target / "en").mkdir(parents=True)
    (target / "en/notes.md").write_text("mine", encoding="utf-8")

    with pytest.raises(UnexpectedFile) as caught:
        await _fetch(manifest, target, server)

    assert caught.value.document == "en/notes.md"
    assert server.requests == []


async def test_a_partial_folder_is_a_typed_refusal(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    (target / PARTIAL_FILE).mkdir(parents=True)

    with pytest.raises(InvalidPublicCorpus, match="folder"):
        await _fetch(manifest, target, server)
    assert server.requests == []


async def test_a_target_that_is_a_file_is_a_typed_refusal(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    target.write_text("not a folder", encoding="utf-8")

    with pytest.raises(InvalidPublicCorpus):
        await _fetch(manifest, target, server)


async def test_an_unreadable_file_is_downloaded_again(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    local = target / "en/concepts/overview/components.md"
    local.chmod(0)

    with pytest.raises(ChangedFile):
        check_snapshot(manifest, target)
    assert await _fetch(manifest, target, server) == (1, 4)
    assert local.read_bytes() == b"# Components\n"


async def test_a_file_in_an_unreadable_folder_cannot_pass(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    hidden = target / "en/hidden"
    hidden.mkdir()
    (hidden / "notes.md").write_text("mine", encoding="utf-8")
    hidden.chmod(0)
    try:
        with pytest.raises(InvalidPublicCorpus, match="listed"):
            check_snapshot(manifest, target)
    finally:
        hidden.chmod(0o700)


async def test_check_names_a_missing_file(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    (target / "uk/concepts/workloads/pods/init-containers.md").unlink()

    with pytest.raises(MissingFile) as caught:
        check_snapshot(manifest, target)

    assert (
        caught.value.document
        == "kubernetes/uk/concepts/workloads/pods/init-containers.md"
    )


async def test_errors_never_repeat_page_text(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    page = "content/en/docs/concepts/workloads/pods/init-containers.md"
    server.files[page] = f"# Init container!\n{MARKER}\n".encode()

    with pytest.raises(ChangedFile) as caught:
        await _fetch(manifest, tmp_path / "snapshot", server)

    assert MARKER not in str(caught.value)
    assert MARKER not in repr(manifest)


@pytest.mark.live
async def test_the_committed_manifest_rebuilds_from_github(tmp_path: Path) -> None:
    manifest = load_manifest(ROOT / "datasets/public-corpus/manifest.json")

    async with httpx.AsyncClient() as client:
        report = await fetch_snapshot(manifest, tmp_path / "snapshot", client)

    assert report.downloaded == len(manifest.files)
    check_snapshot(manifest, tmp_path / "snapshot")
```

`test_committed_manifest_matches_the_committed_selection` reads the real files of Step 2 and Step 6. It fails until you write the manifest in Step 6; that is expected.

**Check.** `uv run pytest tests/test_evaluation_public_corpus.py -q` passes, apart from the committed-manifest test before Step 6.

## Step 5 — Add the command, the make targets, and the ignore rule

**Coding step.**

**In plain words.** This step gives the module a command. One make target writes the manifest from your selection; the other rebuilds and checks the folder of pages. The folder is added to `.gitignore`, so the downloaded pages can never be committed by accident.

Create `scripts/fetch_public_corpus.py`:

```python
"""Rebuild the public Kubernetes corpus from its committed manifest.

    make public-corpus             # download what is missing, verify everything
    make public-corpus-manifest    # (re)write the manifest from the selection

The selection and the manifest live in `datasets/public-corpus/`; the files
go to the Git-ignored `datasets/external/public-corpus/`. A file is kept only
when its size and SHA-256 equal the manifest's. Each run makes at most one
request per pinned file to raw.githubusercontent.com and costs nothing.
Output is Document IDs and counts.
"""

import argparse
import asyncio
import sys
from pathlib import Path

import httpx

from knowledge_service.evaluation_public_corpus import (
    FetchFailed,
    InvalidPublicCorpus,
    build_manifest,
    fetch_snapshot,
    load_manifest,
    load_selection,
    manifest_text,
)

ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / "datasets/public-corpus/selection.json"
MANIFEST = ROOT / "datasets/public-corpus/manifest.json"
SNAPSHOT = ROOT / "datasets/external/public-corpus"


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-manifest", action="store_true")
    arguments = parser.parse_args(argv)
    try:
        async with httpx.AsyncClient() as client:
            if arguments.write_manifest:
                manifest = await build_manifest(load_selection(SELECTION), client)
                MANIFEST.write_text(manifest_text(manifest), encoding="utf-8")
                sys.stdout.write(
                    f"manifest written: {len(manifest['documents'])} Documents\n"
                )
                return 0
            pinned = load_manifest(MANIFEST)
            report = await fetch_snapshot(pinned, SNAPSHOT, client)
    except (InvalidPublicCorpus, FetchFailed) as error:
        sys.stderr.write(f"fetch refused: {type(error).__name__}: {error}\n")
        return 1
    sys.stdout.write(
        f"snapshot verified: {len(pinned.documents)} Documents,"
        f" {report.downloaded} downloaded, {report.reused} already present\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
```

In the `Makefile`, add the two names to the `.PHONY` line after `eval-corpus-manifest`:

```makefile
.PHONY: ... eval-corpus eval-corpus-manifest public-corpus public-corpus-manifest api ...
```

Then add the targets right after `eval-corpus-manifest`:

```makefile
public-corpus: ## Download the pinned public Kubernetes corpus and verify every file
	uv run python scripts/fetch_public_corpus.py

public-corpus-manifest: ## Rewrite the public corpus manifest from its selection
	uv run python scripts/fetch_public_corpus.py --write-manifest
```

The recipe lines start with a tab, not spaces. At the end of `.gitignore`, add:

```gitignore

# Downloaded public corpora (rebuilt from committed manifests)
datasets/external/
```

**Check.** `make help` (or the menu) lists both targets. `git check-ignore datasets/external/public-corpus/LICENSE` prints the path.

## Step 6 — Write the manifest, fetch, and document

**No coding in this step** apart from one documentation section.

This step creates the committed proof, rebuilds the snapshot from it, and records the design.

1. Write the manifest: `make public-corpus-manifest`. Expected: `manifest written: 44 Documents`. It took about 12 seconds.
2. Look at it. `datasets/public-corpus/manifest.json` holds the repository, the commit, one license entry with the license file's size and SHA-256, and 44 Document entries. Confirm it holds no page text.
3. Fetch: `make public-corpus`. Expected: `snapshot verified: 44 Documents, 45 downloaded, 0 already present`.
4. Fetch again: expected `0 downloaded, 45 already present`.
5. Read `datasets/external/public-corpus/ATTRIBUTION.md`. It names the authors, the license, the commit, and every file. This is the license inventory rebuilt from the manifest.
6. Prove a refusal. Change one byte of one pinned hash in a copy of the manifest and fetch into a fresh folder:

```bash
uv run python -c "
import asyncio, json, httpx
from pathlib import Path
from knowledge_service.evaluation_public_corpus import load_manifest, fetch_snapshot
data = json.loads(Path('datasets/public-corpus/manifest.json').read_text())
entry = data['documents'][0]
entry['sha256'] = ('0' if entry['sha256'][0] != '0' else '1') + entry['sha256'][1:]
Path('/tmp/edited.json').write_text(json.dumps(data))
async def main():
    async with httpx.AsyncClient() as client:
        await fetch_snapshot(load_manifest(Path('/tmp/edited.json')), Path('/tmp/edited-snapshot'), client)
asyncio.run(main())
"
rm -rf /tmp/edited.json /tmp/edited-snapshot
```

Expected: a traceback whose last line is `knowledge_service.evaluation_public_corpus.ChangedFile: kubernetes/en/concepts/architecture/leases.md: the download differs from the manifest`.

7. Run the live test once: `uv run pytest tests/test_evaluation_public_corpus.py -m live -q`. Expected: `1 passed`.
8. Document it. In `docs/evaluation.md`, replace the last sentence of the "Evaluation corpus" section, "English material comes from the public corpus of M10-T03.", with this paragraph and section:

```markdown
English material comes from the public corpus below.

### Public corpus

The English and Ukrainian public corpus is 22 concept pages of the Kubernetes documentation, each in both languages: 44 Documents from the `kubernetes/website` repository at one pinned commit, under CC BY 4.0. A Document is named `kubernetes/<language>/<page>`, such as `kubernetes/uk/concepts/workloads/pods/init-containers.md`; the two languages of one page share its `page`, but a Ukrainian page is a volunteer translation and may lag its English pair.

`datasets/public-corpus/selection.json` records the choice: repository, full commit hash, license, and pages. `make public-corpus-manifest` downloads each file once and writes `datasets/public-corpus/manifest.json`, which pins every file by size and SHA-256 and is the license inventory: one entry per license with its file's hash, and every Document naming its license. Only licenses on `APPROVED_LICENSES` (today `CC-BY-4.0`) and only Markdown pages under `content/en/docs/` and `content/uk/docs/` are accepted, so logos, images, and site code are never fetched.

`make public-corpus` rebuilds the snapshot in the Git-ignored `datasets/external/public-corpus/` from the manifest alone. It asks only raw.githubusercontent.com at the pinned commit, follows no redirect, accepts no compressed body, reads no more than the pinned size, and times out each request. A file is written, through a temporary file and a rename, only when its bytes match; a mismatch raises `ChangedFile` naming the Document, and a file the manifest does not list raises `UnexpectedFile` before any download. A second run downloads nothing. Nothing retries: after a failure, running the command again is the retry and fetches only what is still missing. The snapshot also gets the license text and an `ATTRIBUTION.md` naming the authors, license, commit, and every file.
```

**Check.** `make docs-check` passes.

## Step 7 — Run the gates and break it on purpose

**No coding in this step.**

This step proves the checks can fail, not only pass.

1. Run, in order: `make format-check`, `make lint`, `make typecheck`, `make test-unit`, `make docs-check`.
2. **Skip the byte check.** In `fetch_snapshot`, temporarily replace the `if len(content) != ...` condition with `if False:`. Run `uv run pytest tests/test_evaluation_public_corpus.py -q`. Expected: 2 failures, the same-size and the shorter cases of `test_a_changed_upstream_file_is_refused_and_not_written`. The longer case still passes, because the size limit in `_download` stops it first. Undo.
3. **Allow any folder content.** In `_refuse_unexpected`, temporarily put `return` as the first line. Expected: `test_an_unlisted_file_is_refused_before_any_download` and `test_a_file_in_an_unreadable_folder_cannot_pass` fail. Undo.
4. **Follow redirects.** In `_download`, temporarily change `follow_redirects=False` to `follow_redirects=True`. Expected: the redirect case of `test_fetch_refuses_a_reply_that_is_not_the_file` fails, because the client asked a second address. Undo.
5. **Approve a non-commercial license.** Temporarily add `"CC-BY-NC-4.0"` to `APPROVED_LICENSES`. Expected: `test_selection_refuses_an_unapproved_license` fails. Undo.

Tip: if a deliberate break seems to have no effect, run with `PYTHONDONTWRITEBYTECODE=1`. A same-size edit within one second can reuse the old compiled file.

**Check.** Every gate passes after you undo the breaks, and every break failed while it was in place.

## Completion checklist

- [ ] `datasets/public-corpus/selection.json` names the repository, the full commit hash, `CC-BY-4.0`, and 22 pages.
- [ ] `src/knowledge_service/evaluation_public_corpus.py` exists and type-checks.
- [ ] `tests/test_evaluation_public_corpus.py` passes, and the live test passed once.
- [ ] `scripts/fetch_public_corpus.py` and the `public-corpus`, `public-corpus-manifest` targets exist; `datasets/external/` is ignored by Git.
- [ ] `datasets/public-corpus/manifest.json` is committed: 44 Documents, one license entry, no page text.
- [ ] `make public-corpus` reports 45 downloaded on a fresh folder and 0 downloaded on the second run.
- [ ] A manifest with one changed hash is refused with `ChangedFile` naming the Document.
- [ ] `ATTRIBUTION.md` in the snapshot names the authors, license, commit, and every file.
- [ ] `docs/evaluation.md` has the "Public corpus" section, and `make docs-check` passes.
- [ ] Format, lint, types, and unit tests pass; all four deliberate breaks failed while in place.
- [ ] You can say what would prove this design wrong (last reflection question).

When you are done, share your implementation or any error output, and I will review it.

## Reflection questions

1. `make public-corpus` printed "snapshot verified" and finished. Name one way the corpus could still be wrong for evaluation after that moment, which no check here would notice. (Think about a Ukrainian page that is an old translation of its English pair.)
2. You press Ctrl+C while the 30th file is downloading. What is in the folder afterwards, what does the next run do, and why can a half-downloaded page never be used?
3. The fetch has no retry loop. Who retries, and why is an automatic retry not helpful when the error is `ChangedFile`?
4. Why does the fetch ask for `ee8a16e8...` and not `main`? What would a case written today mean in three months if it asked for `main`?
5. A pull request adds `"CC-BY-SA-4.0"` to `APPROVED_LICENSES` to include a new source. What question must the reviewer answer before approving it?
6. What would falsify this design? For example: if two fetches of the same commit ever gave different bytes, or if GitHub stopped serving files by commit hash. What would each of those tell you, and what would you change?
