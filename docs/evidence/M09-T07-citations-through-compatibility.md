# M09-T07 — Citations through compatibility evidence

Completed: 2026-11-30.

## Invariant

Every link an OpenAI client can click under an Answer from
`POST /openai/v1/chat/completions` is the `source_link` of a `citation`
event the native stream sent for this reader, and that link passed the
web-link check (`web_link`). The list under the Answer is a view built from
those events alone: it adds no source and drops none, keeps the native
order, and is absent for an abstention or a failure.

## Owners

- Authorization, Evidence access, `resolve_citations`, `confirm_citations`,
  retries, and the 30-second deadline: the native workflow
  (`AnswerStreamer`), unchanged.
- How the list looks, the link rule, and escaping:
  `src/knowledge_service/compatibility/citations.py` (`with_sources`,
  `closed_fences`, `sources_section`, `web_link`).
- Adding the list in both reply forms: `reply_content` in
  `src/knowledge_service/compatibility/chat.py`, used by `chat_completion`
  and `ChatChunkStream`.
- The reader's language: `question_language` in
  `src/knowledge_service/language.py`, moved from the private `_language` in
  `answering/streaming.py`; the route (`create_chat_completion` in `app.py`)
  passes it to both forms.

## Expected failure

The list shows less, never more. A link that fails the check is shown as a
code span, not dropped and not made clickable. A list hidden by Markdown the
Answer opened (an HTML block) hides sources but shows nothing harmful; the
native `citation` events still hold the record.

## Chosen rendering

OpenAI's `chat.completion` has one text field, `content`, and no field for
sources that Open WebUI reads from an outside model. Open WebUI renders
`content` as Markdown, so the sources go there as a Markdown list. OpenAI's
`message.annotations` with `url_citation` was rejected: it points at
character ranges, while our Citations belong to the whole Answer, and
clients differ in what they show. Text in `content` works for every client
that shows text, and can change later without touching the native API.

Example: an English Question with one Confluence Citation and one local
Markdown Citation.

````markdown
Every employee receives 24 days of leave.

**Sources**

1. [Leave policy \> Annual leave](<https://wiki.example.com/spaces/HR/pages/42#offset=0-120>)
2. Handbook — Time off \> Sick days (` handbook/leave.md#offset=10-200 `)
````

A Ukrainian Question (more Cyrillic letters than Latin) gets the heading
"Джерела", by the same rule that picks the abstention message's language.
When the heading path equals the title or starts with "title > ", only the
path is shown.

## Link rule and escaping

| Rule | Implementation | Regression test |
|---|---|---|
| A link only for an `http`/`https` address that `display_url` returns unchanged, with at most `#offset=N-M` or `#page=N` | `web_link` | `test_a_link_a_reader_should_not_open_is_never_clickable` (15 denials: `javascript:`, `data:`, `file:`, `mailto:`, `ftp:`, uppercase scheme, password, query, other fragment, two fragments, space, `>`, scheme-relative, bidi control, empty), `test_a_checked_web_address_is_clickable` (fragment, port, IPv6, parentheses) |
| The destination in angle brackets, so parentheses are allowed | `_line` | `test_a_checked_web_address_is_clickable` (`https://[::1]:8443/pages/(draft)`) |
| Any other location is a code span with a fence longer than any backtick run inside | `_code` | `test_a_file_path_is_shown_as_code_and_never_a_link`, Hypothesis cases with backticks |
| Every ASCII punctuation mark of a title or heading is escaped | `_plain` | `test_a_title_is_shown_exactly_and_never_runs` (links, images, HTML, autolinks, emphasis, block markers, entities, trailing backslash) |
| Property: links are exactly `web_link(...)`, no image or HTML, one list item | all | `test_only_a_checked_link_is_ever_clickable` (500 examples) |

The tests parse the list with `markdown-it-py` in CommonMark mode and
compare link targets with `MARKDOWN.normalizeLink`.

### Review finding 1: Open WebUI reads `\(` as math

The first version escaped parentheses and brackets with a backslash. Open
WebUI's math extension runs before Markdown's escapes and reads `\(...\)`
and `\[...\]` as math, so a title such as `Install (Linux)` was typeset as a
formula. Fix: `\ ( ) [ ]` are written as character references (`&#92;`,
`&#40;`, `&#41;`, `&#91;`, `&#93;`). Regression test:
`test_a_title_is_never_read_as_math`.

### Review finding 2: an open code fence swallows the list

An Answer may end inside a code fence; the list after it was shown as code.
Fix: `closed_fences` follows Markdown's fence rules (up to three spaces of
indent, same character, at least as long, no backtick in a backtick fence's
info string) and closes a fence left open before the list. Regression test:
`test_a_code_fence_the_answer_leaves_open_is_closed_first` (9 cases).

## Predictions and what happened

Drafted by Claude after reading the lesson, so not blind.

| Prediction (Step 1) | Result |
|---|---|
| Every adapter test that compares an Answer's content with the bare `ANSWER` fails, in both forms, because an Answer now ends with its list; abstention and failure tests do not | Confirmed: those assertions were changed to `ANSWERED_REPLY` or `reply_content(..., Language.ENGLISH)` in Step 7; abstention and error tests were unchanged |
| The fixture link `policy-1.md#offset=0-40` is a file path, so a code span, not a link | Confirmed by `ANSWERED_REPLY`: `1. Policy 1 \> Days (` policy-1.md#offset=0-40 `)` |
| The adapter never sees the native `language`, so the route works it out from the Question with the same rule | Confirmed: `question_language(question.text)` in `create_chat_completion`; `test_the_sources_are_listed_in_the_language_of_the_question` (one body) and `test_a_stream_lists_the_sources_in_the_language_of_the_question` (stream; hard-coding English in the stream fails it: 1 failed, 36 passed) |

## Replay and authorization change

The list is built per request from that request's confirmed Citations. A
repeated request is a new Question, searched and confirmed again for the
reader at that moment, so it cannot replay an older list. If a cited Chunk
is revoked or hidden before the Answer completes, `confirm_citations`
withdraws the whole Answer natively; the adapter sees an abstention and
adds no list.

Cancellation is unchanged from M09-T05 and M09-T06: the list is part of the
one content chunk written after the native decision, so a client that
leaves earlier gets neither text nor list (499 before the stream, a
`cancelled` record during it), and closing the chunks closes the native
stream and the model. Rendering is synchronous and makes no call, so it
adds no point where a cancellation could leave partial state.

## Cost and external calls

The adapter makes no network call, query, or model call of its own.
Rendering is linear in the number of Citations, at most `MAX_EVIDENCE`
(20), and in the Answer's length for the fence scan.

## Deliberate breaks (Step 8)

Each change made alone, run with `PYTHONDONTWRITEBYTECODE=1` on
`tests/test_compatible_citations.py`, `tests/test_compatible_chat.py`, and
`tests/test_compatible_chat_stream.py`, then restored.

| Change | Result |
|---|---|
| `web_link` returns `source_link` first | 23 failed, 131 passed |
| `_plain` returns `_single_line(value)` first | 19 failed, 135 passed |
| `web_link` without the fragment check | 2 failed, 152 passed |
| `_plain` without `_REFERENCES.get(character) or` | 4 failed, 150 passed |
| `with_sources` without `closed_fences` | 4 failed, 150 passed |
| `reply_content` returns `answer.text` for an Answer | 8 failed, 146 passed |
| Restored | 154 passed |

The `_plain` break gave 19 where the prototype gave 18: Hypothesis found one
more failing example.

## Gates

| Gate | Result |
|---|---|
| `uv run ruff format --check .` | 381 files already formatted |
| `uv run ruff check .` | All checks passed |
| `uv run pyright` | 0 errors |
| `make docs-check` | exit 0 |
| `make test-unit` | 3906 passed, 960 deselected (3905 before the completion test) |
| `make test-integration` | 952 passed. The first run gave 951 passed, 1 failed: `test_vector_benchmark_integration.py::test_cleaning_up_ignores_the_request_time_limit`, a timing test (1 ms statement timeout, then VACUUM) this lesson does not touch; alone it gave 10 passed, and the final full run passed |
| `git diff --cached --check` | clean |
| `uv run pre-commit run` | all hooks passed |
| New renderer tests | 55 passed |
| Three adapter test files | 155 passed (154 from the lesson, plus the streamed Ukrainian heading test added at completion) |

## Completion review

Standards and Spec reviewers found no blocking issue. Acted on: the
evidence file was staged before the hooks ran; a streamed Ukrainian-heading
test and the cancellation paragraph were added. Left as non-blocking: the
one-use `destination` variable in `_line`, `_single_line` applied twice
(in `_label` and `_plain`), and the unstated English fallback for
`Language.MIXED` in `sources_section`, which `question_language` never
returns.

## Documentation

- `docs/architecture.md`: how Citations reach an OpenAI client, after the
  streaming paragraph.
- `docs/threat-model.md`: the chat completions entry point lists the
  Markdown sources; the pending row is now only Open WebUI (M09-T08); a new
  Generation abuse case for a Document's title, heading, or link.

## Known limits

- An Answer line such as `<!-- note` or `<pre>` opens an HTML block that
  can hide the list; hidden, not harmful.
- Open WebUI itself is not tested; the tests use a CommonMark parser.
  M09-T08 checks the real screen, including the math extension.
  (M09-T08 found that Open WebUI shows the character references as typed
  and changed the rule; see its evidence.)
- Any `http` host that ingestion keeps, such as `http://localhost:8090`, is
  clickable; narrowing hosts is the ingestion policy's job.
- The list arrives in the same chunk as the text, because the stream holds
  the text until the native decision (M09-T06).

## What would falsify the design

- A clickable link under an Answer that is not the `source_link` of a
  Citation the native stream sent for this reader.
- A clickable link that is not `http` or `https`, or carries a query, a
  password, or another fragment.
- A title or heading that renders as a link, an image, HTML, emphasis, or
  math.
- A list under an abstention or a failure.
- A list that differs from the native Citations in number or order.
