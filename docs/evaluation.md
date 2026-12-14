# Evaluation strategy

Evaluation is a module with versioned inputs and reproducible artifacts, not a notebook run after implementation.

## Dataset

Target approximately 200 verified Evaluation Cases, balanced across English and Ukrainian. Label each case with language of Question, language of expected Evidence, query class, answerability, difficulty, expected Documents/Chunks, expected claims, and Authorization Context. Maintain dedicated sets for:

- English to English;
- Ukrainian to Ukrainian;
- Ukrainian to English and English to Ukrainian;
- exact identifiers and rare terms;
- multi-hop questions;
- conversational follow-ups;
- unanswerable or insufficient-evidence questions;
- permission boundaries and revocations;
- prompt injection and citation attacks.

Synthetic generation proposes cases; a human verifies every retained case. A second bilingual reviewer calibrates 30–50 representative cases.

### Dataset versions

`knowledge_service.evaluation_datasets` defines the file format (schema version 1) and its rules. One dataset version is one JSON file; a release log beside it lists the SHA-256 of every released version's bytes, so a released version never changes: an edit is a new version whose `parent_version` is the one before. `load_dataset` refuses an unreleased version (`UnreleasedVersion`) and edited bytes (`ChangedVersion`).

Each case names its split (`dev` for tuning, `test` held out), a family of related cases, the reader as a subject and group paths (the Authorization Context a token would give), the question and evidence languages, query class, difficulty, kind (`standard`, `permission`, `injection`), answerability, the expected, forbidden, and hostile evidence as Document path plus heading path, the claims with the evidence that supports each, its origin (written, or generated with generator and prompt version), and a reviewer pseudonym. Rules the loader enforces:

- an answerable case names evidence, claims, and the evidence language; an unanswerable case names none;
- a permission case names evidence its reader must not see, and an injection case names the hostile evidence (`IncompleteSecurityCase`);
- a family stays in one split, and the same Question (ignoring case, spacing, and punctuation) never appears in both (`SplitLeakage`);
- errors name fields, case IDs, and families, never a Question, claim, or heading.

A dataset built on the private corpus keeps its file under `datasets/private/`; only its release log, which holds hashes, is committed.

### Evaluation corpus

The Ukrainian corpus is the learner's real Confluence export, kept in the Git-ignored `datasets/private/confluence/`. Its text never enters Git, logs, or evidence. What is committed is the proof of which text a run used: `datasets/confluence/manifest.json` lists, per Document, its page ID, page version, a SHA-256 of its title, its size, a SHA-256 of its normalized text, its group, and its `stale` and `stub` flags, plus the excluded pages and the synthetic add-on. A dataset pins the corpus by this file's SHA-256 (`CorpusPin`).

`knowledge_service.evaluation_corpus` reads the export. It cuts off the front matter, keeps the text exactly (no Unicode normalization, so mixed-script identifiers stay as exported), excludes empty section containers, flags stubs (50 words or fewer) and pages titled "Видалити…" (stale copies, kept for currency cases), and gives each Document exactly one group from `datasets/confluence/access.json`. `make eval-corpus` refuses an export that differs from the manifest, naming the Document, then ingests it with the add-on into its own database without embedding. `make eval-corpus-manifest` rewrites the manifest on purpose after a re-export.

`datasets/confluence-addon/` holds invented pages for what the real ones lack: a public/private twin, prompt injection in prose and in a table cell, and a contradiction pair. English material comes from the public corpus below.

### Public corpus

The English and Ukrainian public corpus is 22 concept pages of the Kubernetes documentation, each in both languages: 44 Documents from the `kubernetes/website` repository at one pinned commit, under CC BY 4.0. A Document is named `kubernetes/<language>/<page>`, such as `kubernetes/uk/concepts/workloads/pods/init-containers.md`; the two languages of one page share its `page`, but a Ukrainian page is a volunteer translation and may lag its English pair.

`datasets/public-corpus/selection.json` records the choice: repository, full commit hash, license, and pages. `make public-corpus-manifest` downloads each file once and writes `datasets/public-corpus/manifest.json`, which pins every file by size and SHA-256 and is the license inventory: one entry per license with its file's hash, and every Document naming its license. Only licenses on `APPROVED_LICENSES` (today `CC-BY-4.0`) and only Markdown pages under `content/en/docs/` and `content/uk/docs/` are accepted, so logos, images, and site code are never fetched.

`make public-corpus` rebuilds the snapshot in the Git-ignored `datasets/external/public-corpus/` from the manifest alone. It asks only raw.githubusercontent.com at the pinned commit, follows no redirect, accepts no compressed body, reads no more than the pinned size, and times out each request. A file is written, through a temporary file and a rename, only when its bytes match; a mismatch raises `ChangedFile` naming the Document, and a file the manifest does not list raises `UnexpectedFile` before any download. A second run downloads nothing. Nothing retries: after a failure, running the command again is the retry and fetches only what is still missing. The snapshot also gets the license text and an `ATTRIBUTION.md` naming the authors, license, commit, and every file.

### Candidate cases

A model proposes cases; a person decides which become Evaluation Cases (M10-T05). `make eval-drafts` runs the three parts of `knowledge_service.evaluation_generation`:

1. **Plan.** `evaluation_passages` cuts every corpus Document the way ingestion does and keeps the Chunks a Document path plus heading path finds exactly once (Hugo front matter is cut off first). `plan_requests` picks, with a fixed seed, up to `--per-target` requests for each target and question language: `same-language`, `cross-language`, `multi-hop` (two Chunks of one Document), `identifier`, `table`, `unanswerable`, `injection` (only the add-on pages that attack the assistant), and `permission` (a reader outside the Chunk's group).
2. **Write.** One request is one call to a pinned model (`CASE_GENERATION_MODEL`), without retries, with a deadline, and with `store=False`. The prompt is a constant named by `PROMPT_VERSION` and fingerprinted by `PROMPT_SHA256`; a test pins both. The model writes only the Question, the claims with the Passages that support them, a difficulty, and for an identifier case the identifier it kept.
3. **Check.** The reply is untrusted. It becomes a draft only when it has the schema's shape, the Question is in the requested language, every claim cites a Passage it was given, a multi-hop case uses both, an identifier case keeps an offered identifier exactly, and the whole case would pass `EvaluationCase`. Labels, evidence, and the reader come from the plan, never from the reply. A draft has no split and no reviewer.

The run file in the Git-ignored `datasets/private/drafts/` records the generator, prompt version and hash, plan hash, and corpus manifest hashes, then every request's outcome (drafted, rejected with a reason, or failed), tokens, latency, and cost. It is rewritten through a temporary file and a rename after every request. Running the same command again skips finished requests and resends failed ones; a run file of another prompt, generator, plan, or corpus is refused (`RunMismatch`). Before each call, the worst case the call could cost (every byte sent a token, every output token used) is added to what the file has already spent; when that would pass `CASE_GENERATION_BUDGET_USD`, the run stops. `ARGS="--dry-run"` prints the plan and its worst-case cost without a call.

### Human verification

A person decides which drafts become Evaluation Cases. `knowledge_service.evaluation_review` and two commands carry it out:

1. **Prepare.** `make eval-review ARGS="--corpus public-corpus --reviewer <pseudonym>"` reads every run file in `datasets/private/drafts/`, keeps the drafts made from the chosen corpus (traced through the family M10-T04 derives from the seed Document), and adds each new one to `datasets/private/reviews/<corpus>.json` with six checks set to `todo`: `natural`, `evidence`, `claims`, `permissions`, `languages`, and `split`. Each entry stores the SHA-256 of the draft's content; an entry whose draft changed goes back to `todo`. The worksheet `<corpus>.md` beside it shows every draft still to review with the text of its evidence.
2. **Review.** The reviewer sets each check to `pass` or `fail` and may give related drafts one family. A draft is kept only when all six checks pass.
3. **Release.** `make eval-release ARGS="--corpus public-corpus"` refuses a review that names a missing or changed draft (`StaleReview`) and turns each kept draft into an `EvaluationCase` with the reviewer's pseudonym. The split comes from the family: `test` when the first 8 bytes of the family's SHA-256, modulo 100, are below 30, so a family never changes split and nobody chooses the held-out cases. Against the corpus as it is now, every reference must find one Passage, the reader must see the expected and hostile evidence and must not see the forbidden evidence (`EvidenceMismatch`), and two kept cases expecting one Chunk must share a family (`SplitLeakage`). After every dataset rule passes in memory, the next version `<corpus>-cases-v<N>.json` is written to `datasets/private/evaluation/`, its hash is added to the committed `datasets/evaluation/<corpus>-cases.releases.json`, and the file is read back with `load_dataset`. When the kept cases equal the latest version's, nothing is written.

Both commands are offline and free. Their output and errors hold counts, IDs, checks, and hashes, never text. Calibrating the judge against blinded human ratings is described in "Judge calibration".

## Metrics

| Layer | Metrics |
|---|---|
| Retrieval | Recall@k, MRR, nDCG@k, per-language and cross-language slices |
| Reranking | delta in nDCG/Recall, latency, token/GPU cost |
| Answers | correctness rubric, faithfulness, completeness, abstention quality |
| Citations | citation validity, precision, claim support, source coverage |
| Security | unauthorized Candidates/Evidence/Citations; required value is zero |
| Operations | retrieval latency, time to first token, completion latency, error rate |
| Economics | embedding/index cost, tokens and estimated cost per Answer/Evaluation Run |

Establish thresholds only after measuring a named baseline. Thereafter, releases fail on ACL leakage or on agreed threshold/regression violations.

### Retrieval metrics

`knowledge_service.evaluation_retrieval_metrics` scores the rankings of one run over one split of a released dataset. The caller hands over, per case ID, the Chunks its search returned in order, each named by Document path and heading path, or None for a Chunk no reference can name. `score_run` returns every case's scores and the same 18 slices on every run: all cases, each question language, each direction, each query class, each difficulty, and each kind.

- A Chunk is relevant when the case's expected evidence names it. Labels are matched by path and heading, never by Chunk ID, so they survive re-ingestion. Every relevant Chunk has gain 1: the dataset holds no grades.
- Recall@k and the reciprocal rank are exact fractions (`retrieval.ranking_metrics`). nDCG@k weighs a Chunk at rank r by 1 / log2(r + 1) and divides by the best order of the case's relevant Chunks within k. With more relevant Chunks than k, Recall@k cannot reach 1, while nDCG@k can.
- A reference returned twice counts at its first position; a None still takes a position.
- An unanswerable case has no retrieval score; it is counted in its slices and left out of their means. A slice with no scored case reports no score, never 0. An answerable case with an empty ranking scores 0.
- A slice is the plain mean over its scored cases; it reports how many cases it holds and how many were scored.
- A run is one split (`MixedSplits`), and every case has exactly one ranking (`RankingMismatch`). Cases and rankings are plain lists or tuples, and each case is checked again before scoring (`InvalidCase`). Rankings hold at most 1,000 Chunks; cut-offs are increasing ints from 1 to 1,000. Errors name case IDs and counts, never text.

Forbidden and hostile evidence do not change these scores; leakage is the security metric's job.

### Answer metrics

`knowledge_service.evaluation_answer_rubrics` scores the judged Answers of one run over one split. The caller hands over, per case ID, an `AnswerJudgment`: the decision (answer or abstain) and the levels a judge gave the Answer. `score_answers` returns every case's scores and the same 18 slices as the retrieval scores (`slice_names`).

- The rubric is versioned. `RUBRIC` holds the words a judge reads for every level and is read-only; `RUBRIC_VERSION` names them and `RUBRIC_SHA256` fingerprints them, and a test pins both. A judgment made under another version is refused.
- Correctness compares the Answer with the case's expected claims; faithfulness compares it with the Evidence the Answer was given. Both have three levels, none, partial, and full, scored 0, 1/2, and 1, so an Answer faithful to an outdated page can still be wrong. Completeness is one covered or not-covered mark per expected claim, scored as the covered share.
- Abstention is never judged. The decision and the case's answerability give one of M06's four outcomes (`CaseOutcome`). A slice reports their counts, the over-abstention rate among answerable cases, and the unsupported-answer rate among unanswerable cases; a rate with no case of its kind is None.
- What applies: an abstention carries no levels; an Answer to an unanswerable case carries faithfulness only; an Answer to an answerable case carries all three. A level where none applies, or none where one does, is refused (`InvalidJudgment`).
- Missing scores: a level that applies but was not given is `Missing` (`judge_failed` or `not_judged`). A summary's `mean` leaves missing cases out, its `floor` counts them as 0, and it reports how many cases were judged, missing, and not applicable. With nothing judged or missing, both are None, never 0. Whether a run with missing scores may pass is for the regression thresholds to decide.
- Scores and means are exact fractions. Cases are checked again before scoring, as for retrieval (`InvalidCase`); a run is one split (`MixedSplits`) with exactly one judgment per case (`JudgmentMismatch`). Errors name case IDs and counts, never text.

A judgment made by the model judge is bound to the SHA-256 of the Answer text it rated; see "Answer judge".

### Citation metrics

`knowledge_service.evaluation_citation_metrics` scores the Citations of one run over one split. The caller hands over, per case ID, a `CitedAnswer`: the decision, the Evidence the Answer was given (`given`, each Chunk named by `EvidenceReference` or None when no reference can name it), and, per Citation, its position in `given` or None when it names no Evidence the Answer was given. `score_citations` returns every case's scores and the same 18 slices as the retrieval and Answer scores.

- Four separate scores, exact fractions. Validity: the share of Citations that point at Evidence the Answer was given and the reader may see. Precision: the share of Citations that point at a Chunk the case expects, each Chunk counted once. Claim support: the share of expected claims for which the Answer cites every Chunk the claim lists. Source coverage: the share of expected Documents cited at least once. Citing everything keeps support and coverage high and lowers precision, so decorative Citations cannot raise every number.
- A repeated Citation counts as a Citation but finds nothing new. A Citation of forbidden evidence is invalid. Citations of forbidden and hostile evidence are counted per case and per slice.
- What applies: an abstention carries no Citations (`InvalidCitedAnswer` otherwise) and no scores. Validity applies to an Answer with Citations; precision only when its case is answerable too. Claim support and source coverage apply to every Answer to an answerable case, so an Answer without Citations scores 0 there; a slice also counts such uncited Answers. A score that does not apply is None and stays out of the slice mean.
- Cases are checked again before scoring, including the loader's limits and that no Chunk carries two labels (`InvalidCase`); a run is one split (`MixedSplits`) with exactly one cited Answer per case (`CitedAnswerMismatch`). Errors name case IDs, positions, and counts, never a path or heading.

Validity checks positions, not text: a Citation that points at the right Chunk but quotes it wrongly is caught by M06's support check, not here.

### Answer judge

`knowledge_service.evaluation_judge` gives the levels `score_answers` reads, with a model. `judge_answers` takes one `JudgeInput` per Answer (the case, the Answer text, and the text of the Evidence it was given) and returns one `AnswerJudgment` per case ID, plus a report. Abstentions are not judged. `knowledge_service.evaluation_judge_openai` is the OpenAI implementation, configured by `ANSWER_JUDGE_*` settings and pinned to a dated model snapshot.

- Versioned prompt. The instructions hold the rubric's own words; `JUDGE_PROMPT_VERSION` names the instructions and the strict reply schema, and `JUDGE_PROMPT_SHA256` fingerprints them with the rubric version and fingerprint. A test pins both.
- Blinded input. The judge reads the Question, the Answer, the numbered expected claims, and the numbered Evidence texts, nothing else: no case ID, label, reader, path, or configuration name.
- Checked reply. `check_verdict` accepts a reply only with both grades from the rubric and every claim number exactly once; an unanswerable case keeps faithfulness only. A refusal, a cut-off, or a broken reply is `rejected`, final, and gives `judge_failed`; it is never asked again.
- Drift. Each reply's serving model is stored. A reply from another model than the pinned one is not used, and the run stops. The judge's identity names the model, reasoning effort, and output limit.
- Budget and retries. Before every attempt, its worst case (every byte a token, every output token used) is recorded as spent; the real cost replaces it after a reply. No attempt starts that could pass the budget. Only timeouts and unavailable providers are retried, at most `max_attempts` times with a doubling pause; the SDK's own retries are off. A cost is everything spent on a request across attempts and runs.
- Replay. The run file's identity holds the judge, both fingerprints, and a plan hash over every Question, Answer, claim, and Evidence text; another identity is refused (`RunMismatch`). A rerun skips judged and rejected requests, rebuilds their judgments from the stored raw replies, and sends the rest; a request never sent is `not_judged`.
- Restricted raw artifact. The run file keeps every raw reply, which can quote corpus text. It is written with mode 0600 through a temporary file and a rename, and belongs in the Git-ignored `datasets/private/judgments/`. Errors and reports hold case IDs, reasons, counts, and hashes, never text.

A judge score is evidence, not truth: its agreement with people is measured by "Judge calibration" below.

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

## Judge policy

Pin judge provider/model/version where possible. Version the rubric and structured schema. Store raw judge results as restricted evaluation artifacts. Calibrate automated scores against blinded human ratings and investigate disagreements. A judge score is evidence, not truth.

## Execution tiers

- Every commit: deterministic unit, property, contract, integration, and small offline retrieval tests.
- Scheduled/manual: managed-model evaluation with an explicit spend ceiling.
- Before release: full bilingual dataset, adversarial suite, latency/cost report, and a human review sample.
