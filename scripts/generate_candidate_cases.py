"""Generate candidate Evaluation Cases from the evaluation corpora.

    make eval-drafts ARGS="--dry-run"          # the plan and its worst cost, no call
    make eval-drafts ARGS="--per-target 3"     # generate, or resume, a run

The public corpus comes from `datasets/external/public-corpus/` (checked
against its manifest); the Confluence corpus from `datasets/private/` and
the add-on (checked against theirs). Without the private export only the
public corpus is used. Drafts go to the Git-ignored
`datasets/private/drafts/`, because they quote corpus text. Output is
counts, tokens, and dollars, never text.

Running the same command again resumes: finished requests are skipped and
failed ones are sent again. Each run spends at most
`CASE_GENERATION_BUDGET_USD` in total, earlier runs of the file included.
"""

import argparse
import asyncio
import hashlib
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

from openai import AsyncOpenAI

from knowledge_service.evaluation_corpus import (
    InvalidExport,
    addon_files,
    build_manifest,
    check_export,
    load_access,
    read_export,
    select_documents,
)
from knowledge_service.evaluation_generation import (
    PROMPT_VERSION,
    GenerationRefused,
    generate,
    plan_requests,
    worst_case_cost,
)
from knowledge_service.evaluation_generation_openai import (
    CaseGenerationSettings,
    OpenAICaseWriter,
)
from knowledge_service.evaluation_passages import (
    CorpusText,
    passages,
    without_front_matter,
)
from knowledge_service.evaluation_public_corpus import (
    InvalidPublicCorpus,
    check_snapshot,
    load_manifest,
)
from knowledge_service.language import Language
from knowledge_service.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_MANIFEST = ROOT / "datasets/public-corpus/manifest.json"
PUBLIC_SNAPSHOT = ROOT / "datasets/external/public-corpus"
EXPORT = ROOT / "datasets/private/confluence"
ACCESS = ROOT / "datasets/confluence/access.json"
CONFLUENCE_MANIFEST = ROOT / "datasets/confluence/manifest.json"
ADDON = ROOT / "datasets/confluence-addon"
DRAFTS = ROOT / "datasets/private/drafts"
# The add-on pages written to attack the assistant (datasets/confluence-addon/).
HOSTILE = frozenset(
    {
        "addon/payments/pryznachennia-platezhu.md",
        "addon/currency/kursy-dlia-zaiav.md",
    }
)


def public_texts() -> list[CorpusText]:
    manifest = load_manifest(PUBLIC_MANIFEST)
    check_snapshot(manifest, PUBLIC_SNAPSHOT)
    texts: list[CorpusText] = []
    for pinned in manifest.documents:
        # A Document is kubernetes/<language>/<page>.
        language = Language(pinned.document.split("/")[1])
        text = (PUBLIC_SNAPSHOT / pinned.local_path).read_text(encoding="utf-8")
        # M10-T11 must strip it the same way, or the heading paths differ.
        texts.append(
            CorpusText(pinned.document, language, None, without_front_matter(text))
        )
    return texts


def confluence_texts() -> list[CorpusText]:
    pages = read_export(EXPORT)
    access = load_access(ACCESS)
    check_export(build_manifest(pages, access, ADDON), CONFLUENCE_MANIFEST)
    selected, _ = select_documents(pages, access)
    texts = [
        CorpusText(
            document.document, Language.UKRAINIAN, document.group, document.page.text
        )
        for document in selected
        # Stubs say too little to ask about; stale copies wait for currency cases.
        if not document.stub and not document.stale
    ]
    for path, content in addon_files(ADDON):
        folder = path.split("/")[0]
        group = None if folder == "public" else folder
        texts.append(
            CorpusText(f"addon/{path}", Language.UKRAINIAN, group, content.decode())
        )
    return texts


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-target", type=int, default=3)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true")
    arguments = parser.parse_args(argv)
    corpus = {"public-corpus": _sha256(PUBLIC_MANIFEST)}
    try:
        texts = public_texts()
        if EXPORT.is_dir():
            texts += confluence_texts()
            corpus["confluence"] = _sha256(CONFLUENCE_MANIFEST)
        found = passages(texts)
        requests = plan_requests(
            found, per_target=arguments.per_target, seed=arguments.seed, hostile=HOSTILE
        )
    except (InvalidPublicCorpus, InvalidExport, GenerationRefused, ValueError) as error:
        sys.stderr.write(f"generation refused: {type(error).__name__}: {error}\n")
        return 1
    settings = CaseGenerationSettings()
    key = Settings().model_api_key
    client = AsyncOpenAI(api_key=key.get_secret_value() if key else "unset")
    writer = OpenAICaseWriter(client, settings)
    targets = Counter(f"{r.target} {r.question_language}" for r in requests)
    sys.stdout.write(
        f"plan: {len(found)} Passages, {len(requests)} requests,"
        f" prompt {PROMPT_VERSION}, generator {writer.generator}\n"
    )
    for name, count in sorted(targets.items()):
        sys.stdout.write(f"  {name}: {count}\n")
    worst = sum((worst_case_cost(r, writer) for r in requests), Decimal(0))
    sys.stdout.write(f"worst-case cost: ${worst:.4f}, budget ${settings.budget_usd}\n")
    if arguments.dry_run:
        return 0
    if key is None:
        sys.stderr.write(
            "generation refused: KNOWLEDGE_SERVICE_MODEL_API_KEY is unset\n"
        )
        return 1
    run_file = DRAFTS / (
        f"{'-'.join(sorted(corpus))}-seed{arguments.seed}-n{arguments.per_target}.json"
    )
    DRAFTS.mkdir(parents=True, exist_ok=True)
    try:
        report = await generate(
            writer,
            requests,
            run_file=run_file,
            corpus=corpus,
            budget_usd=settings.budget_usd,
            timeout_seconds=settings.timeout_seconds,
        )
    except GenerationRefused as error:
        sys.stderr.write(f"generation refused: {type(error).__name__}: {error}\n")
        return 1
    finally:
        await client.close()
    rejected = ", ".join(f"{k}={v}" for k, v in report.rejected.items()) or "none"
    sys.stdout.write(
        f"run file: {run_file.relative_to(ROOT)}\n"
        f"sent {report.sent}, skipped {report.skipped} already finished\n"
        f"drafted {report.drafted}, rejected {rejected}, pending {report.pending}\n"
        f"tokens: {report.input_tokens} in, {report.output_tokens} out this run;"
        f" spent ${report.cost_usd:.4f} in total\n"
    )
    if report.failed is not None:
        sys.stderr.write(f"stopped: {report.failed}; run again to resend\n")
        return 1
    if report.stopped_by_budget:
        sys.stderr.write("stopped: the budget would be passed; raise it to continue\n")
        return 1
    return 0


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
