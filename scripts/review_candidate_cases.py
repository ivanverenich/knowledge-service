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
