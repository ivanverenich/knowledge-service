# M09-T07 — Preserve Citations through compatibility

Task: [M09-T07 — Preserve Citations through compatibility](../curriculum/milestones/M09-product-interfaces/M09-T07-preserve-citations-through-compatibility.md)

Ukrainian version: [M09-T07-preserve-citations-through-compatibility.uk.md](M09-T07-preserve-citations-through-compatibility.uk.md)

## What you will do

This lesson makes an Answer's sources visible to an OpenAI client such as Open WebUI. Since M09-T05 the adapter at `/openai/v1/chat/completions` has sent only the Answer's text. The native stream also sends one `citation` event per source, but the adapter has dropped them, so an Open WebUI user cannot see where an Answer came from. Now the adapter adds a short list of sources under the Answer, written in Markdown, which Open WebUI renders.

This lesson includes coding. Steps 2 to 7 write code and tests; Steps 1, 8, 9, and 10 do not.

A concrete example. A user asks "How many days of annual leave do I get?". Two Chunks are cited: one from a Confluence page and one from a local Markdown file. Before this lesson the assistant message was only the first line. Now it is:

````markdown
Every employee receives 24 days of leave.

**Sources**

1. [Leave policy \> Annual leave](<https://wiki.example.com/spaces/HR/pages/42#offset=0-120>)
2. Handbook — Time off \> Sick days (` handbook/leave.md#offset=10-200 `)
````

Open WebUI shows a bold "Sources", then a clickable "Leave policy > Annual leave" that opens the wiki page, then "Handbook — Time off > Sick days" followed by the file path in code font, which is not clickable. A Ukrainian question gets the heading "Джерела" instead.

| What the task asks | Where it is done |
|---|---|
| State the invariant, the expected failure, and who owns retries and authorization | Block 1; Step 1 |
| Choose and document a compatible citation rendering that keeps human links | Blocks 1 to 3; Steps 3 and 9 |
| Native structured Citations stay authoritative | Block 1; Step 4 (the native stream is not changed) |
| Open WebUI-visible output resolves only validated, authorized sources | Blocks 1 to 3; Steps 3 and 6 |
| Test success, boundary, and failure or denial cases | Steps 6 and 7 |
| Explain what would falsify the design | Step 8 and the reflection questions |
| Evidence, gates, and documentation | Steps 9 and 10 |

Terms this lesson needs:

- **Rendering:** turning Markdown text into what the reader sees. `[Leave](<https://wiki.example.com>)` is rendered as the word "Leave" that opens the wiki page when clicked.
- **Autolink:** a link the renderer makes by itself from plain text that looks like an address. In the GitHub flavour of Markdown, which Open WebUI uses, the plain words `www.example.com` already become a link.
- **Backslash escape:** a backslash before a punctuation mark tells Markdown "this is just the character". `\[` shows `[` and never starts a link.
- **Character reference:** another way to write one character in Markdown or HTML, by its number. `&#40;` shows `(`. It contains no backslash, which matters in Block 4.
- **Code span:** text between backticks, such as `` `handbook/leave.md` ``. The renderer shows it in code font and never turns anything inside it into a link.
- **Code fence:** a line of three or more backticks (or tildes) that starts a code block. Everything after it is shown as code until a matching closing line.

## Before you begin

This section explains each decision the lesson's code depends on. Each block shows a real situation in this project, what would go wrong without the decision, the fact underneath it, and the fix. Read it first: the steps rely on it.

### 1. The sources travel as text, and the native events stay the record

The native stream for one Answer already holds structured Citations. For the example above it sends, after the text, two `citation` events like this one:

```json
{"evidence_id":"E3f9a1c0b","document_id":"6b1d...","title":"Leave policy","heading_path":"Leave policy > Annual leave","source_link":"https://wiki.example.com/spaces/HR/pages/42#offset=0-120","excerpt":"Every employee receives 24 days..."}
```

What happens today, in order, for one request through the adapter:

| Moment | Native workflow | Adapter | What the Open WebUI user sees |
|---|---|---|---|
| 1 | Searches as this reader, asks the model | Waits | Nothing yet |
| 2 | Checks every cited Chunk again (`confirm_citations`), then sends text, `citation` events, usage, and `completion` | Reads all events with `AnswerEventReader` | Nothing yet |
| 3 | Done | Sends `reply_content(answer)`: the text only | "Every employee receives 24 days of leave." and no sources |

The hidden basic fact: OpenAI's `chat.completion` has one text field for the assistant's message, `content`. It has no field for "the sources of this answer" that Open WebUI reads from an outside model. So whatever we want the user to see must be inside `content`. Open WebUI renders `content` as Markdown, so Markdown is how a link becomes clickable.

How bad it is today: no security problem, but the user cannot check an Answer, which is the whole point of a cited Answer. Every later adapter (MCP in M11) would face the same choice.

The fix is a view, not a new record. The adapter builds the list only from the `citation` events it already reads. Those events passed `resolve_citations` (the model can name only this request's Evidence) and `confirm_citations` (each Chunk is still there and still visible to this reader) before they were sent. The adapter adds no source of its own and drops none. The native API is not changed at all: a native client still gets the structured events, and they stay the record of what was cited. An abstention or a failure has no Citations, so it gets no list.

```python
# Was (M09-T05): the sources are read and then dropped
if answer.outcome is StreamOutcome.ANSWERED:
    return answer.text

# Became: the same text, then a list built only from the native Citations
if answer.outcome is StreamOutcome.ANSWERED:
    return with_sources(answer.text, answer.citations, language)
```

The invariant to write in your evidence: every link an OpenAI client can click under an Answer is the `source_link` of a Citation the native stream sent for this reader, and passed the web-link check of Block 2. Who owns what: the native workflow owns authorization, the confirmation of Citations, retries, and the deadline; the adapter owns only how the list looks. The expected failure is a list that shows less, never more: a link that fails the check is shown as plain code, not dropped silently and not made clickable.

An everyday analogy: the native Citations are the bibliography in the book's database. The list under the Answer is the printed footnote. You can print it nicely, but you print only what the database says.

### 2. Only a checked web address becomes a link

A Citation's `source_link` comes from ingestion. In this project it has two shapes:

| Source | `source_link` | Can a reader open it in a browser? |
|---|---|---|
| Confluence page | `https://wiki.example.com/spaces/HR/pages/42#offset=0-120` | Yes |
| Local directory | `handbook/leave.md#offset=10-200` | No: it is a path on the server |

Ingestion already cleaned both (`display_url` and `display_text` in `ingestion/provenance.py`): no password in the address, no query, no invisible characters. But its docstring says plainly that "whether a link may be opened is the interface's decision". This lesson is that interface.

The hidden basic fact: a Markdown renderer makes a link out of anything that looks like one. If we wrote the local path as plain text, a path such as `www.evil.example/leave.md` would become a clickable autolink in Open WebUI. And if we made every `source_link` a Markdown link, a link like `javascript:alert(1)` or `file:///etc/passwd` would be clickable too.

So the adapter decides with one small function, `web_link`. It returns the link only when all of these hold:

- the part before `#` is an `http` or `https` address that `display_url` returns unchanged (so it is already in its clean form: lowercase scheme, ASCII host, no query, no password);
- the part after `#`, if any, is exactly the anchor's own `#offset=N-M` or `#page=N`.

Anything else is shown as a code span, which no renderer turns into a link:

```text
https://wiki.example.com/spaces/HR/pages/42#offset=0-120  ->  [Leave policy](<https://wiki.example.com/...#offset=0-120>)
handbook/leave.md#offset=10-200                           ->  Handbook (` handbook/leave.md#offset=10-200 `)
javascript:alert(1)                                       ->  Handbook (` javascript:alert(1) `)
https://wiki.example.com/page?token=abc                   ->  Handbook (` https://wiki.example.com/page?token=abc `)
```

The link goes inside angle brackets, `(<...>)`. In that form Markdown allows parentheses in the address, which wiki paths sometimes have, and `display_url` already refused `<`, `>`, spaces, and line breaks, so nothing can close it early.

How bad it would be without it: a Confluence page is written by people we do not fully trust (the threat model's "Document author"). Without the check, a page's link field could put a `javascript:` link under a trusted Answer.

### 3. A Document's title must stay text

The title and heading come from the Document, so a Document author chooses them. Here is what happens with a planted title if the adapter writes it as it is:

| Step | What happens |
|---|---|
| 1 | An author names a Confluence page `[Reset your password](https://evil.example)` |
| 2 | The page is synced; the title is cleaned for invisible characters, but brackets are ordinary characters, so they stay |
| 3 | A user's Answer cites a Chunk of that page |
| 4 | The adapter writes `1. [Reset your password](https://evil.example)` |
| 5 | Open WebUI shows a clickable "Reset your password" under a trusted Answer, leading to the attacker's site |

The hidden basic fact: in Markdown almost every ASCII punctuation mark can mean something. `[` and `]` start link text, `!` an image, `<` HTML, `*` and `_` emphasis, `#` a heading, `.` and `:` complete autolinks. A backslash in front of any ASCII punctuation mark turns it back into just that character.

The fix: `_plain` escapes every ASCII punctuation mark of a title or heading. Then nothing a Document says can become a link, an image, HTML, emphasis, or an autolink, and the reader still sees the title exactly.

```text
Was:     1. [Reset your password](https://evil.example)
Became:  1. &#91;Reset your password&#93;&#40;https\:\/\/evil\.example&#41;
Shown:   1. [Reset your password](https://evil.example)      <- plain text, not a link
```

The `&#91;` forms come from Block 4. The same title is shown, character for character, but it does nothing.

The analogy: putting a stranger's words in quotation marks. Everyone can read them, but they are not your instructions.

### 4. Review finding: Open WebUI reads `\(` as math

The first version escaped every punctuation mark with a backslash, including parentheses. The adversarial review rebuilt Open WebUI's Markdown setup and found this:

| Step | What happens |
|---|---|
| 1 | A page is titled `Install (Linux)` |
| 2 | The first version wrote `1. Install \(Linux\)` |
| 3 | Open WebUI adds a math extension to its Markdown renderer. It treats `\(...\)` and `\[...\]` as inline or display math |
| 4 | That extension runs before Markdown's own escapes, so it sees `\(Linux\)` first |
| 5 | The user sees "Install" followed by "Linux" typeset as a formula, or a red math error |

The hidden basic fact: a backslash escape is a Markdown rule. Open WebUI's math extension reads the text before Markdown's rules run, so for it a backslash followed by a parenthesis means "start of math". Any title with "(v2)" or "[draft]" was affected. Nothing became clickable, because the math library does not make links by default, but the titles were damaged.

The fix: write the five risky characters as character references, which have no backslash. Every other punctuation mark keeps its backslash.

```python
# Was: every punctuation mark escaped with a backslash
f"\\{character}" if character in _PUNCTUATION else character

# Became: \ ( ) [ ] as character references, the rest as before
_REFERENCES.get(character)
or (f"\\{character}" if character in _PUNCTUATION else character)
```

| Character | Written as | Shown as |
|---|---|---|
| `(` `)` | `&#40;` `&#41;` | `(` `)` |
| `[` `]` | `&#91;` `&#93;` | `[` `]` |
| `\` | `&#92;` | `\` |
| `$` and any other ASCII punctuation | `\$` and so on | itself; the math extension starts only at a bare `$` |

### 5. Review finding: an open code fence swallows the list

The list is added after the Answer's text. The native support check refuses an Answer with images, tags that load something, or links that are not in the Evidence, but it allows code, because a code example is a normal Answer. The review found:

| Step | What happens |
|---|---|
| 1 | The model writes an Answer that ends with an open code fence: `Run this:` then a new line with three backticks and the command, and no closing line |
| 2 | The adapter adds two line breaks and `**Sources**` and the list |
| 3 | Markdown is still inside the code block, so the heading and the list are shown as code |
| 4 | The user sees the raw text `1. [Leave policy...](<https://...>)` in a grey box; no link is clickable |

The hidden basic fact: a fenced code block lasts until a closing fence of the same character, at least as long, or until the end of the message. Blank lines do not end it.

How bad it is: the sources are hidden, nothing harmful is shown. A planted Document could steer the model into it.

The fix: `closed_fences` reads the Answer line by line, the way Markdown does, and if a fence is still open at the end, it adds a closing line with the same fence. `with_sources` calls it before adding the list.

````text
Was:      Run this:\n```\nmake up  +  \n\n**Sources**...      -> the list is code
Became:   Run this:\n```\nmake up\n```  +  \n\n**Sources**...  -> the list is a list
````

### 6. The heading follows the language of the Question

The native workflow chooses the language of its fixed messages, such as an abstention, with a small rule in `answering/streaming.py`: Ukrainian when the Question has more Cyrillic letters than Latin ones, otherwise English. The heading of the list should follow the same rule, or a Ukrainian user would get Ukrainian abstentions but an English "Sources".

The rule was private (`_language`). This lesson moves it to `knowledge_service.language` as `question_language`, and both the native workflow and the route use it. Nothing about the native behaviour changes.

### Other decisions

- **No title twice.** A heading path usually starts with the Document's first heading, which is usually its title, so "Leave policy — Leave policy > Annual leave" would repeat itself. When the heading path equals the title or starts with "title > ", only the path is shown.
- **Why not OpenAI's `annotations` field?** Some OpenAI models return `message.annotations` with `url_citation` entries that point at character ranges in the text. Our Citations belong to the whole Answer, not to a range of it, and OpenAI clients differ in what they show. Markdown in `content` works for every client that shows text. This can change later without touching the native API.

### Known limits

- **An HTML block the Answer opens.** An Answer line such as `<!-- note` or `<pre>` starts an HTML block that can run to the end of the message and hide the list. The native support check refuses tags that load or run something; a comment or `<pre>` is still possible. The list is hidden, not harmful, and the native events still hold the Citations.
- **Open WebUI itself is not tested here.** The tests parse the list with a CommonMark parser (`markdown-it-py`, already a dependency). Open WebUI uses another renderer with extensions; M09-T08 connects it and checks the real screen.
- **Hosts ingestion accepts.** `display_url` accepts any `http` host, such as `http://localhost:8090`. A link the ingestion policy keeps is clickable. Narrowing that is the ingestion policy's job, not the adapter's.
- **Sources arrive with the text.** The stream holds the text until the native decision (M09-T06), so the list arrives in the same chunk as the text.

## Step 1 — Read, predict, and see the current behaviour

No coding in this step.

This step makes sure you know what the adapter sends today before you change it.

Read `src/knowledge_service/compatibility/chat.py` (`reply_content`) and `src/knowledge_service/answering/citations.py` (`CitationPayload`). Then run the adapter tests:

```bash
uv run pytest -q -p no:cacheprovider tests/test_compatible_chat.py tests/test_compatible_chat_stream.py
```

Expected: all pass. Write three predictions in your notes before you go on:

1. Which existing tests will fail once the list is added under the Answer, and why?
2. For the test fixtures, the source link is `policy-1.md#offset=0-40`. Will it be a link or code?
3. Where does the Answer's language come from, given that the adapter never sees the native `language` value?

Also write the invariant, the owners, and the expected failure from Block 1 in your own words.

## Step 2 — Make the Question's language rule public

Coding step.

**In plain words.** The native workflow already decides whether a reader gets English or Ukrainian fixed messages. This step moves that small rule to the shared language module, so the adapter can use the same rule for its "Sources" heading. Afterwards the native workflow behaves exactly as before.

| File | Change |
|---|---|
| `src/knowledge_service/language.py` | Add `question_language` at the end |
| `src/knowledge_service/answering/streaming.py` | Import it, use it, delete `_language` |

At the end of `src/knowledge_service/language.py`, add:

```python
def question_language(text: str) -> Language:
    """Ukrainian when a Question has more Cyrillic letters than Latin ones.

    The language of the fixed messages a reader is shown, such as an
    abstention's; English otherwise.
    """
    cyrillic = sum(1 for c in text if "\u0400" <= c <= "\u04ff")
    latin = sum(1 for c in text if c.isascii() and c.isalpha())
    return Language.UKRAINIAN if cyrillic > latin else Language.ENGLISH
```

In `src/knowledge_service/answering/streaming.py`, change the import:

```python
from knowledge_service.language import Language, question_language
```

In `AnswerStreamer`, where the plan is built, replace `language=_language(question.text),` with:

```python
            language=question_language(question.text),
```

Then delete the whole `_language` function at the end of the file, with the two blank lines before it.

Check:

```bash
uv run pyright src/knowledge_service/language.py src/knowledge_service/answering/streaming.py
uv run pytest -q -p no:cacheprovider tests/test_streaming.py
```

Expected: 0 errors, and all streaming tests pass.

## Step 3 — Write the renderer

Coding step.

**In plain words.** This file turns an Answer's Citations into the short list a person sees. It closes any code block the Answer left open, writes a heading in the reader's language, and writes one line per Citation. Each line names the place in the Document. It links to the source only when the source is a clean web address, and otherwise shows the location as code. Anything a Document wrote is shown as plain characters that do nothing.

| Function | What it does |
|---|---|
| `with_sources` | The Answer's text, then the list; the text unchanged when there are no Citations |
| `closed_fences` | Closes a code fence the text left open (Block 5) |
| `sources_section` | The heading and the numbered lines |
| `web_link` | The link when a reader may open it, else `None` (Block 2) |
| `_line` | One line: a link, or the name and the location as code |
| `_label` | Title and headings, without the title twice |
| `_plain` | Escapes punctuation (Blocks 3 and 4) |
| `_code` | A code span with a fence longer than any backtick run inside |

Create `src/knowledge_service/compatibility/citations.py`:

````python
"""An Answer's Citations, shown to an OpenAI client as a list of sources.

OpenAI's chat completion has no field for an Answer's sources that every
client shows, so the adapter writes them under the Answer's text, in
Markdown, which Open WebUI renders. The native `citation` events stay the
record of what was cited: this list is drawn from them alone, after the
server has confirmed each one for this reader, and adds nothing of its own.

What the rendering promises:

- **Only the native Citations.** One numbered line per Citation, in the
  native order; no list for an abstention or a failure.
- **A link only to a web page.** A source link becomes a clickable link
  only when it is an `http` or `https` address the ingestion policy would
  show unchanged, with at most the anchor's own fragment (`#offset=...` or
  `#page=...`). Any other location, such as a file path, is shown as code,
  so no renderer turns it into a link.
- **Text stays text.** Every ASCII punctuation mark in a title or heading
  is escaped, so neither can open a link, an image, HTML, or emphasis, or
  become an automatic link; the reader sees the title exactly. A backslash,
  parenthesis, or square bracket is written as a character reference, such
  as `&#40;`, never with a backslash in front: Open WebUI reads a backslash
  before a parenthesis or bracket as the start of math, before Markdown's
  escapes.
- **After the whole Answer.** A code fence the Answer leaves open is closed
  first, so the list is never shown as code.
- **In the reader's language.** The heading is "Sources" or "Джерела", by
  the rule that picks the language of the abstention message.
"""

import re
import string
from collections.abc import Sequence
from typing import Final

from knowledge_service.answering.citations import CitationPayload
from knowledge_service.ingestion.chunking import HEADING_SEPARATOR
from knowledge_service.ingestion.provenance import display_url
from knowledge_service.language import Language

_HEADINGS: Final = {Language.ENGLISH: "Sources", Language.UKRAINIAN: "Джерела"}
# The fragment an anchor adds after its location: where the Chunk starts.
_ANCHOR_FRAGMENT: Final = re.compile(r"#(?:offset=\d+-\d+|page=\d+)")
_PUNCTUATION: Final = frozenset(string.punctuation)
# Written as character references: escaped with a backslash they would
# start math in Open WebUI.
_REFERENCES: Final = {
    "\\": "&#92;",
    "(": "&#40;",
    ")": "&#41;",
    "[": "&#91;",
    "]": "&#93;",
}
# A line that opens or closes a fenced code block: up to three spaces, then
# three or more backticks or tildes, then the rest of the line.
_FENCE: Final = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_LINE_END: Final = re.compile(r"\r\n|\r|\n")
_BACKTICKS: Final = re.compile(r"`+")


def with_sources(
    text: str, citations: Sequence[CitationPayload], language: Language
) -> str:
    """The Answer's text, then its list of sources, if it has any."""
    if not citations:
        return text
    return closed_fences(text) + sources_section(citations, language)


def closed_fences(text: str) -> str:
    """`text`, with a code fence it leaves open closed on a line of its own."""
    fence: str | None = None
    for line in _LINE_END.split(text):
        matched = _FENCE.fullmatch(line)
        if matched is None:
            continue
        run, rest = matched.group(1), matched.group(2)
        if fence is None:
            # The info string of a backtick fence holds no backtick.
            if not (run[0] == "`" and "`" in rest):
                fence = run
        elif run[0] == fence[0] and len(run) >= len(fence) and not rest.strip(" \t"):
            fence = None
    return text if fence is None else f"{text}\n{fence}"


def sources_section(citations: Sequence[CitationPayload], language: Language) -> str:
    """The Markdown list of sources to add after the Answer, or "" for none."""
    if not citations:
        return ""
    heading = _HEADINGS.get(language, _HEADINGS[Language.ENGLISH])
    lines = [
        f"{number}. {_line(citation)}"
        for number, citation in enumerate(citations, start=1)
    ]
    return f"\n\n**{heading}**\n\n" + "\n".join(lines)


def web_link(source_link: str | None) -> str | None:
    """The link itself when a reader may open it, else None."""
    if source_link is None:
        return None
    location, mark, fragment = source_link.partition("#")
    if display_url(location) != location:
        return None
    if mark and not _ANCHOR_FRAGMENT.fullmatch(mark + fragment):
        return None
    return source_link


def _line(citation: CitationPayload) -> str:
    label = _plain(_label(citation.title, citation.heading_path))
    link = web_link(citation.source_link)
    if link is not None:
        text = label or _plain(link)
        # An angle-bracket destination may hold parentheses; `display_url`
        # already refused `<`, `>`, spaces, and line breaks.
        destination = f"(<{link}>)"
        return f"[{text}]{destination}"
    location = _single_line(citation.source_link or "")
    if not location:
        return label
    code = _code(location)
    return f"{label} ({code})" if label else code


def _label(title: str, heading_path: str | None) -> str:
    """The title and the headings, without the title twice.

    A heading path often starts with the Document's own first heading,
    which is usually its title: then the path alone names the place.
    """
    title = _single_line(title)
    heading = _single_line(heading_path or "")
    if not heading:
        return title
    if not title or heading == title or heading.startswith(title + HEADING_SEPARATOR):
        return heading
    return f"{title} — {heading}"


def _single_line(value: str) -> str:
    return " ".join(value.split())


def _plain(value: str) -> str:
    """`value` on one line, with every ASCII punctuation mark escaped."""
    return "".join(
        _REFERENCES.get(character)
        or (f"\\{character}" if character in _PUNCTUATION else character)
        for character in _single_line(value)
    )


def _code(value: str) -> str:
    """`value` as a code span: a fence of backticks longer than any inside."""
    runs = {len(run) for run in _BACKTICKS.findall(value)}
    width = 1
    while width in runs:
        width += 1
    fence = "`" * width
    # One space on each side is dropped by the renderer; it lets the value
    # start or end with a backtick.
    return f"{fence} {value} {fence}"
````

Two details worth seeing. In `_code`, the fence must be longer than any run of backticks inside the value. A path with `` ` `` in it would otherwise end the code span early, and the rest would be read as Markdown. In `closed_fences`, the line `if not (run[0] == "`" and "`" in rest)` follows a Markdown rule: a line like ```` ``` a`b ```` is not a fence, because a backtick fence's info text may not hold a backtick.

Check:

```bash
uv run pyright src/knowledge_service/compatibility/citations.py
uv run python -c "from knowledge_service.compatibility.citations import web_link; print(web_link('javascript:alert(1)'), web_link('https://wiki.example.com/p#page=2'))"
```

Expected: 0 errors, then `None https://wiki.example.com/p#page=2`.

## Step 4 — Add the list in both reply forms

Coding step.

**In plain words.** Both forms of the reply, the single JSON body and the stream, get their text from one function, `reply_content`. This step lets that function add the list after an Answer and gives it the reader's language. The stream passes the language through. Abstentions and failures stay exactly as they were.

In `src/knowledge_service/compatibility/chat.py`, add two imports next to the other `knowledge_service` imports:

```python
from knowledge_service.compatibility.citations import with_sources
```

```python
from knowledge_service.language import Language
```

Replace everything from `def chat_completion(` down to, but not including, `def chat_usage(` with the code below. `completion_id` in the middle is unchanged; only `chat_completion` and `reply_content` change.

```python
def chat_completion(
    answer: StreamedAnswer,
    *,
    model: CompatibleModel,
    created: int,
    language: Language,
) -> ChatCompletion:
    """The completion for an Answer that was answered or abstained.

    An Answer keeps its text and lists its sources; an abstention shows its
    fixed message, as a native client shows it. A failed Answer has no
    completion: the route answers it with an error.
    """
    content = reply_content(answer, language)
    return ChatCompletion(
        id=completion_id(answer.request_id),
        created=created,
        model=model.model_id,
        choices=[ChatChoice(message=AssistantMessage(content=content))],
        usage=chat_usage(answer),
    )


def completion_id(request_id: UUID) -> str:
    """The completion's ID: the request's, so logs and replies match."""
    return f"chatcmpl-{request_id.hex}"


def reply_content(answer: StreamedAnswer, language: Language) -> str:
    """What the client shows: the Answer with its sources, or the abstention."""
    if answer.outcome is StreamOutcome.ANSWERED:
        return with_sources(answer.text, answer.citations, language)
    if answer.outcome is StreamOutcome.ABSTAINED and answer.message is not None:
        return answer.message
    raise ValueError("only an answered or abstained Answer has a completion")
```

In `src/knowledge_service/compatibility/chat_stream.py`, import the language:

```python
from knowledge_service.language import Language
```

Add `language: Language,` to `ChatChunkStream.__init__`, between `include_usage` and `failed`, and keep it:

```python
        include_usage: bool,
        language: Language,
        failed: Callable[[StreamedAnswer | None], CompatibleError],
    ) -> None:
        self._events = events
        self._id = completion_id
        self._model = model.model_id
        self._created = created
        self._include_usage = include_usage
        self._language = language
```

In `_translated`, replace the content line with:

```python
            yield self._chunk({"content": reply_content(answer, self._language)})
```

Check: `uv run pyright src/knowledge_service/compatibility` reports 0 errors. `app.py` still calls both with the old arguments; Step 5 fixes that.

## Step 5 — Pass the language from the route

Coding step.

**In plain words.** The route is the only place that still has the user's Question. This step works out the Question's language there, with the rule from Step 2, and hands it to both reply forms.

In `src/knowledge_service/app.py`, add the import after the `knowledge_service.jobs` import block:

```python
from knowledge_service.language import question_language
```

In `create_chat_completion`, in the `ChatChunkStream(...)` call, add a line after `include_usage=...`:

```python
                language=question_language(question.text),
```

Lower down, replace the `chat_completion(...)` call with:

```python
        completion = chat_completion(
            answer,
            model=offered_model,
            created=int(time.time()),
            language=question_language(question.text),
        )
```

Check:

```bash
uv run pyright src
```

Expected: 0 errors. The tests still call the old signatures, so a project-wide `uv run pyright` reports them until Step 7.

## Step 6 — Test the renderer

Coding step.

**In plain words.** These tests read the list the way a Markdown renderer does and check what a person could click. They try links that must never open, titles that try to be links, images, HTML, or math, Answers that leave a code block open, and hundreds of random inputs. They pass only if the one clickable thing is the checked web link.

| Test | What it proves |
|---|---|
| `test_a_web_page_is_a_link_named_by_its_place` | The exact Markdown for a Confluence link |
| `test_a_file_path_is_shown_as_code_and_never_a_link` | A local path is code |
| `test_every_citation_is_listed_once_in_the_native_order` | Order and count follow the native Citations |
| `test_the_heading_is_in_the_readers_language`, `test_no_citations_add_nothing` | Heading and the empty case |
| `test_the_title_is_not_repeated_by_its_headings` | The `_label` rule |
| `test_a_link_a_reader_should_not_open_is_never_clickable` | Denial: `javascript:`, `data:`, `file:`, `mailto:`, query, password, unknown fragment, spaces, `>` |
| `test_a_checked_web_address_is_clickable` | Boundary: page fragment, port, IPv6, parentheses |
| `test_a_title_is_shown_exactly_and_never_runs` | Block 3 |
| `test_a_title_is_never_read_as_math` | Block 4 (review regression) |
| `test_a_code_fence_the_answer_leaves_open_is_closed_first` | Block 5 (review regression) |
| `test_only_a_checked_link_is_ever_clickable` | Hypothesis, 500 random Citations: links are exactly `web_link(...)`, no image or HTML, one list item |

The helper `links` parses the Markdown with `markdown-it-py` and collects every link target. The parser writes some characters in a link percent-encoded (`[` becomes `%5B`), so the tests compare against `MARKDOWN.normalizeLink(link)`, the same encoding. In the Hypothesis test, titles go through `display_text` first, because the native side never sends a title with control characters.

Create `tests/test_compatible_citations.py`:

````python
"""The sources an OpenAI client sees under an Answer, read as Markdown.

Open WebUI renders an assistant message as Markdown, so these tests parse
the rendered list with a CommonMark parser and look at what a reader could
click: only a checked web link may become a link, and no title, heading,
or location can become a link, an image, or HTML.
"""

from typing import Final

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from markdown_it import MarkdownIt
from markdown_it.token import Token

from knowledge_service.answering.citations import CitationPayload
from knowledge_service.compatibility.citations import (
    sources_section,
    web_link,
    with_sources,
)
from knowledge_service.ingestion.provenance import display_text
from knowledge_service.language import Language

DOCUMENT_ID: Final = "00000000-0000-0000-0000-000000002001"
WIKI: Final = "https://wiki.example.com/spaces/HR/pages/42"
MARKDOWN: Final = MarkdownIt("commonmark")


def cited(
    title: str = "Leave policy",
    heading_path: str | None = "Leave policy > Annual leave",
    source_link: str | None = f"{WIKI}#offset=0-120",
    evidence_id: str = "E0000000a",
) -> CitationPayload:
    return CitationPayload(
        evidence_id=evidence_id,
        document_id=DOCUMENT_ID,
        title=title,
        heading_path=heading_path,
        source_link=source_link,
        excerpt="Every employee receives 24 days of leave.",
    )


def inline_tokens(markdown: str) -> list[Token]:
    """Every inline token of the rendered Markdown, nested ones included."""
    found: list[Token] = []
    for block in MARKDOWN.parse(markdown):
        found.append(block)
        found.extend(block.children or [])
    return found


def links(markdown: str) -> list[str]:
    """Where each link leads, as the renderer wrote it into the page."""
    return [
        str(token.attrs["href"])
        for token in inline_tokens(markdown)
        if token.type == "link_open"
    ]


def items(markdown: str) -> list[str]:
    """What a reader sees on each line of the list, as plain text."""
    shown: list[str] = []
    for block in MARKDOWN.parse(markdown):
        if block.type == "inline" and block.level == 3:
            shown.append(
                "".join(
                    child.content
                    for child in block.children or []
                    if child.type in ("text", "code_inline")
                )
            )
    return shown


def item_kinds(markdown: str) -> set[str]:
    """The kinds of token inside the list's items."""
    return {
        child.type
        for block in MARKDOWN.parse(markdown)
        if block.type == "inline" and block.level == 3
        for child in block.children or []
    }


def test_a_web_page_is_a_link_named_by_its_place() -> None:
    section = sources_section([cited()], Language.ENGLISH)

    destination = f"(<{WIKI}#offset=0-120>)"
    assert section == (
        f"\n\n**Sources**\n\n1. [Leave policy \\> Annual leave]{destination}"
    )
    assert links(section) == [MARKDOWN.normalizeLink(f"{WIKI}#offset=0-120")]


def test_a_file_path_is_shown_as_code_and_never_a_link() -> None:
    section = sources_section(
        [cited(source_link="handbook/leave.md#offset=0-40")], Language.ENGLISH
    )

    assert section.endswith(
        "1. Leave policy \\> Annual leave (` handbook/leave.md#offset=0-40 `)"
    )
    assert links(section) == []
    assert items(section) == [
        "Leave policy > Annual leave (handbook/leave.md#offset=0-40)"
    ]


def test_every_citation_is_listed_once_in_the_native_order() -> None:
    first = cited(title="B", heading_path=None, evidence_id="E0000000b")
    second = cited(title="A", heading_path=None, source_link=None)

    section = sources_section([first, second], Language.ENGLISH)

    assert items(section) == ["B", "A"]
    assert links(section) == [MARKDOWN.normalizeLink(f"{WIKI}#offset=0-120")]


def test_the_heading_is_in_the_readers_language() -> None:
    assert "**Джерела**" in sources_section([cited()], Language.UKRAINIAN)
    assert "**Sources**" in sources_section([cited()], Language.ENGLISH)


def test_no_citations_add_nothing() -> None:
    assert sources_section([], Language.ENGLISH) == ""


@pytest.mark.parametrize(
    ("title", "heading_path", "shown"),
    [
        ("Leave policy", "Leave policy > Annual leave", "Leave policy > Annual leave"),
        ("Leave policy", "Leave policy", "Leave policy"),
        ("Handbook", "Leave > Annual", "Handbook — Leave > Annual"),
        ("Handbook", None, "Handbook"),
        ("Leave", "Leave policy > Annual", "Leave — Leave policy > Annual"),
        ("", "Annual leave", "Annual leave"),
    ],
)
def test_the_title_is_not_repeated_by_its_headings(
    title: str, heading_path: str | None, shown: str
) -> None:
    section = sources_section(
        [cited(title=title, heading_path=heading_path, source_link=None)],
        Language.ENGLISH,
    )

    assert items(section) == [shown]


@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)",
        "data:text/html,<b>x</b>",
        "file:///etc/passwd",
        "mailto:hr@example.com",
        "ftp://files.example.com/leave.pdf",
        "HTTPS://wiki.example.com/page",
        "https://user:secret@wiki.example.com/page",
        "https://wiki.example.com/page?token=abc",
        "https://wiki.example.com/page#section-2",
        "https://wiki.example.com/page#offset=1-2#offset=3-4",
        "https://wiki.example.com/a page",
        "https://wiki.example.com/page>[x](https://evil.example)",
        "//evil.example/page",
        "https://xn--80ak6aa92e.com/page\u202e",
        "",
    ],
)
def test_a_link_a_reader_should_not_open_is_never_clickable(link: str) -> None:
    section = sources_section([cited(source_link=link)], Language.ENGLISH)

    assert web_link(link) is None
    assert links(section) == []
    assert not [
        token
        for token in inline_tokens(section)
        if token.type in ("image", "html_inline", "html_block")
    ]


@pytest.mark.parametrize(
    "link",
    [
        WIKI,
        f"{WIKI}#page=3",
        "http://localhost:8090/display/HR/Leave+policy",
        "https://[::1]:8443/pages/(draft)",
    ],
)
def test_a_checked_web_address_is_clickable(link: str) -> None:
    section = sources_section([cited(source_link=link)], Language.ENGLISH)

    assert links(section) == [MARKDOWN.normalizeLink(link)]


@pytest.mark.parametrize(
    "title",
    [
        "[click](https://evil.example)",
        "![tracker](https://evil.example/pixel.png)",
        "<img src=x onerror=alert(1)>",
        "<script>alert(1)</script>",
        "Visit www.evil.example or https://evil.example now",
        "**bold** _it_ `code` ~~gone~~",
        "# Heading\n- item\n> quote",
        "Leave &amp; sick days &#60;b&#62;",
        "back\\slash at the end\\",
        "1. looks like a list",
    ],
)
def test_a_title_is_shown_exactly_and_never_runs(title: str) -> None:
    section = sources_section(
        [cited(title=title, heading_path=None, source_link=None)], Language.ENGLISH
    )

    assert items(section) == [" ".join(title.split())]
    assert links(section) == []
    assert not item_kinds(section) & {
        "image",
        "html_inline",
        "html_block",
        "em_open",
        "strong_open",
        "s_open",
    }


@pytest.mark.parametrize(
    "title",
    [
        "Install (Linux)",
        "[draft] Leave policy",
        "Formula \\(x\\) and \\[y\\]",
        "C:\\Users\\(shared)",
    ],
)
def test_a_title_is_never_read_as_math(title: str) -> None:
    # Open WebUI reads a backslash before a parenthesis or bracket as math.
    for link in (None, WIKI):
        section = sources_section(
            [cited(title=title, heading_path="Setup (v2)", source_link=link)],
            Language.ENGLISH,
        )

        for opening in ("\\(", "\\)", "\\[", "\\]"):
            assert opening not in section
        assert items(section) == [f"{title} — Setup (v2)"]


@pytest.mark.parametrize(
    ("text", "closed"),
    [
        ("Answer\n```", "Answer\n```\n```"),
        ("Answer\n~~~~ python\ncode", "Answer\n~~~~ python\ncode\n~~~~"),
        ("````\n```", "````\n```\n````"),
        ("Answer\r\n```", "Answer\r\n```\n```"),
        ("```\ncode\n```", "```\ncode\n```"),
        ("Use ``` a`b to quote", "Use ``` a`b to quote"),
        ("``` a`b", "``` a`b"),
        ("    ```", "    ```"),
        ("Plain answer.", "Plain answer."),
    ],
)
def test_a_code_fence_the_answer_leaves_open_is_closed_first(
    text: str, closed: str
) -> None:
    reply = with_sources(text, [cited()], Language.ENGLISH)

    assert reply == closed + sources_section([cited()], Language.ENGLISH)
    assert links(reply) == [MARKDOWN.normalizeLink(f"{WIKI}#offset=0-120")]


def test_an_answer_without_citations_is_left_as_it_is() -> None:
    assert with_sources("Answer\n```", [], Language.ENGLISH) == "Answer\n```"


_ANY_TEXT = st.text(
    st.characters(codec="utf-8", exclude_categories=("Cs",)), max_size=60
)
# A title or heading as the native side sends it: cleaned for display.
_SHOWN_TEXT = _ANY_TEXT.map(display_text)
_LINKISH = st.one_of(
    _ANY_TEXT,
    _ANY_TEXT.map(WIKI.__add__),
    _ANY_TEXT.map("javascript:".__add__),
    st.sampled_from(["#offset=1-2", "#page=4", "`", "``x``", "x`", "<", ">", ")"]),
)


@settings(max_examples=500, deadline=None)
@given(
    title=_SHOWN_TEXT,
    heading_path=st.none() | _SHOWN_TEXT,
    source_link=st.none() | _LINKISH,
)
def test_only_a_checked_link_is_ever_clickable(
    title: str, heading_path: str | None, source_link: str | None
) -> None:
    section = sources_section(
        [cited(title=title, heading_path=heading_path, source_link=source_link)],
        Language.ENGLISH,
    )

    allowed = web_link(source_link)
    assert links(section) == (
        [] if allowed is None else [MARKDOWN.normalizeLink(allowed)]
    )
    kinds = {token.type for token in inline_tokens(section)}
    assert not kinds & {"image", "html_inline", "html_block"}
    # One list of one item: nothing inside it started a block of its own.
    blocks = [token.type for token in MARKDOWN.parse(section)]
    assert blocks.count("list_item_open") == 1
    assert blocks.count("ordered_list_open") == 1
    if heading_path is None and source_link is None and title.strip():
        assert items(section) == [" ".join(title.split())]
````

Check:

```bash
uv run pytest -q -p no:cacheprovider tests/test_compatible_citations.py
```

Expected: `55 passed`.

## Step 7 — Update the adapter tests

Coding step.

**In plain words.** The older adapter tests expected the bare Answer text. Now an Answer always ends with its list, so these tests must expect the list too. You also add one test that a Ukrainian question gets the Ukrainian heading.

In `tests/test_compatible_chat.py`, after `ASK = chat(("user", QUESTION.text))`, add the expected reply for the fixtures. The fixture's link is a file path, so it is code:

```python
# The Answer with the one Citation the fakes confirm: a file path, so code.
ANSWERED_REPLY = (
    f"{ANSWER}\n\n**Sources**\n\n1. Policy 1 \\> Days (` policy-1.md#offset=0-40 `)"
)
```

In `test_openais_client_reads_the_answer_as_a_chat_completion`, replace the content assertion with:

```python
    assert (choice.message.role, choice.message.content) == (
        "assistant",
        ANSWERED_REPLY,
    )
```

After `test_an_abstention_is_a_completion_with_its_fixed_message`, add:

```python
async def test_the_sources_are_listed_in_the_language_of_the_question() -> None:
    response = await post(
        app_with(), chat(("user", "Скільки днів щорічної відпустки я отримую?"))
    )

    assert response.status_code == 200
    content = response.json()["choices"][0]["message"]["content"]
    assert content == ANSWERED_REPLY.replace("**Sources**", "**Джерела**")
```

In `tests/test_compatible_chat_stream.py`:

| Where | Change |
|---|---|
| Imports | Add `from knowledge_service.compatibility.citations import with_sources`, and `ANSWERED_REPLY,` to the `from test_compatible_chat import (...)` list |
| `chunk_stream` | Add `language=Language.ENGLISH,` after `include_usage=include_usage,` |
| `test_a_strict_client_rebuilds_the_native_answer` | See below |
| `test_any_answer_text_is_rebuilt_exactly` | See below |
| `test_text_that_looks_like_framing_stays_inside_its_chunk` | See below |
| `test_text_a_native_client_replaces_is_never_sent` | `reply_content(native(blocks), Language.ENGLISH)`, and assert no list |
| `test_openais_client_streams_the_answer` | `assert content == ANSWERED_REPLY` |
| `test_the_stream_is_server_sent_events_named_for_the_request` | `assert reply.content == ANSWERED_REPLY` |
| `test_an_answer_withdrawn_after_its_text_streams_only_the_message` | `reply_content(expected, Language.ENGLISH)` |
| `test_a_strict_client_and_a_native_client_rebuild_the_same_answer` | `== reply_content(expected, Language.ENGLISH) == ANSWERED_REPLY` |
| `test_streaming_with_empty_options_streams_without_usage` | `(ANSWERED_REPLY, None)` |

The three replacements marked "see below":

```python
    assert reply.content == reply_content(native(blocks), Language.ENGLISH)
    assert reply.content.startswith(native(blocks).text + "\n\n**Sources**\n\n1. ")
```

```python
    answer = native(blocks)
    assert answer.text == "".join(deltas)
    assert reply.content == with_sources(
        answer.text, answer.citations, Language.ENGLISH
    )
```

```python
    assert strict_reply(raw).content == reply_content(native(blocks), Language.ENGLISH)
    assert strict_reply(raw).content.startswith(text)
```

And in `test_text_a_native_client_replaces_is_never_sent`:

```python
    assert reply.content == reply_content(native(blocks), Language.ENGLISH)
    assert "**Sources**" not in reply.content
```

The Hypothesis test uses `with_sources`, not `+ sources_section`: random text can hold a line of three backticks, and then the fence is closed first.

Check:

```bash
uv run pytest -q -p no:cacheprovider tests/test_compatible_citations.py tests/test_compatible_chat.py tests/test_compatible_chat_stream.py
uv run pyright
```

Expected: `154 passed`, and 0 errors.

## Step 8 — Break it on purpose

No coding in this step.

This step proves the tests guard the promises that matter most. Make one change at a time, run, write down the result, and undo the change by hand. Do not use `git checkout` on a file with uncommitted work: it throws that work away.

Run each time with bytecode off, so Python does not reuse an old compiled file:

```bash
PYTHONDONTWRITEBYTECODE=1 uv run pytest -q -p no:cacheprovider tests/test_compatible_citations.py tests/test_compatible_chat.py tests/test_compatible_chat_stream.py
```

| Change in `compatibility/citations.py` (or `chat.py`) | On the prototype |
|---|---|
| In `web_link`, add `return source_link` as its first line | `23 failed, 131 passed` |
| In `_plain`, add `return _single_line(value)` as its first line | `18 failed, 136 passed` |
| In `web_link`, delete the fragment check (`if mark and not ...: return None`) | `2 failed, 152 passed` |
| In `_plain`, remove `_REFERENCES.get(character) or`, keeping the parentheses that follow | `4 failed, 150 passed` |
| In `with_sources`, return `text + sources_section(...)` without `closed_fences` | `4 failed, 150 passed` |
| In `chat.py`, make `reply_content` return `answer.text` for an Answer | `8 failed, 146 passed` |

After undoing each change: `154 passed`. Hypothesis picks random inputs, so a count can differ by one or two; every change must still fail.

What would falsify the design: a clickable link under an Answer that is not the `source_link` of a Citation the native stream sent for this reader; a link that is not `http` or `https`; a title that renders as a link, image, HTML, emphasis, or math; a list shown under an abstention or a failure; or a list that differs from the native Citations in number or order.

## Step 9 — Update the architecture and threat model

No coding in this step.

The documents should say how Citations reach an OpenAI client.

In `docs/architecture.md`, after the paragraph about `stream: true` (it ends with "`failed` after an error event, else `cancelled`."), add a blank line and:

```markdown
An Answer's Citations reach an OpenAI client as text, because OpenAI's
chat completion has no field for sources that Open WebUI shows. Under
the Answer, in both forms, the adapter adds a Markdown list: a bold
"Sources" heading ("Джерела" for a Ukrainian Question) and one numbered
line per native `citation` event, in order, naming the Document's
headings, or its title and headings. The line links to the source only
when its link is an `http` or `https` address that `display_url` leaves
unchanged, with at most the anchor's `#offset=` or `#page=` fragment;
any other location, such as a file path, is shown as a code span, and
every ASCII punctuation mark of a title or heading is escaped, so
nothing a Document says becomes a link, an image, or HTML
(`compatibility/citations.py`). A backslash, parenthesis, or square
bracket is written as a character reference, because Open WebUI reads
one after a backslash as math, and a code fence the Answer leaves open
is closed before the list. The list is a view: the native `citation`
events stay the record of what was cited, and an abstention or a
failure has no list.
```

In `docs/threat-model.md`, in the entry points table, at the end of the `` `POST /openai/v1/chat/completions` `` row, replace "never a value |" with:

```markdown
never a value. An Answer's confirmed Citations follow its text as a Markdown list; only a checked `http` or `https` source link is clickable |
```

Replace the next row

```markdown
| Citations through the adapter, Open WebUI | Users | M09-T07 to M09-T08 |
```

with:

```markdown
| Open WebUI | Users | M09-T08 |
```

In the Generation table, before the row "A Question floods the model to run up cost", add:

```markdown
| A Document's title, heading, or link turns the adapter's list of sources into a link, an image, or HTML in Open WebUI | `compatibility/citations.py` escapes every ASCII punctuation mark of a title or heading, links only an `http` or `https` address that `display_url` leaves unchanged, and shows any other location as a code span; `tests/test_compatible_citations.py::test_only_a_checked_link_is_ever_clickable` parses the list with a CommonMark parser | Rendering in Open WebUI itself (M09-T08) |
```

Check: `make docs-check` exits 0.

## Step 10 — Run the gates and write the evidence

No coding in this step.

Add the new files to git before the hooks run: pre-commit only looks at files git tracks.

```bash
git add -A
uv run ruff format --check .
uv run ruff check .
uv run pyright
make docs-check
make test-unit
make test-integration
git diff --cached --check
uv run pre-commit run
```

On the prototype these gave: 381 files already formatted, all checks passed, 0 errors, docs-check exit 0, and `3905 passed` unit. The integration suite was not run on the prototype. This lesson adds no integration test and changes no SQL, so it should pass as before, with PostgreSQL, Keycloak, and Redis up.

Then write `docs/evidence/M09-T07-citations-through-compatibility.md` in your own words:

- the invariant, the owners, and the expected failure (Block 1);
- the chosen rendering, with the example from "What you will do", and why text in `content` and not a new field;
- the link rule and the escaping rule (Blocks 2 to 4), and the two review findings with their regression tests;
- your predictions from Step 1 and what happened;
- replay and authorization change: the list is built per request from that request's confirmed Citations, so a repeated request is a new Question, and a Citation revoked before the answer withdraws the whole Answer natively, with no list;
- cost and external calls: the adapter makes no call of its own; rendering is linear in at most `MAX_EVIDENCE` (20) Citations;
- the deliberate breaks of Step 8 and the gate results;
- the known limits, and what would falsify the design.

## Completion checklist

- [ ] An Answer through `/openai/v1/chat/completions`, as one body and as a stream, ends with a "Sources" list (Ukrainian question: "Джерела") with one line per native Citation, in order.
- [ ] An abstention and a failure have no list.
- [ ] Only an `http` or `https` link that `display_url` leaves unchanged, with at most `#offset=` or `#page=`, is clickable; a file path, `javascript:`, a query, or another fragment is shown as code.
- [ ] A title or heading with `[`, `!`, `<`, `*`, `www.`, `(`, or `\` is shown exactly and does nothing.
- [ ] A code fence the Answer leaves open is closed before the list.
- [ ] The native API and its `citation` events are unchanged; the native workflow uses `question_language` with the same behaviour.
- [ ] `tests/test_compatible_citations.py` gives `55 passed`; the three adapter test files give `154 passed`; each deliberate break in Step 8 fails, and the restored code passes.
- [ ] `docs/architecture.md` and `docs/threat-model.md` are updated, and every gate in Step 10 passes, hooks included.
- [ ] The evidence file is written in your own words.

## Reflection questions

1. A user reads an Answer in Open WebUI and clicks its first source. Trace where that address came from, step by step, from the Confluence page to the click. At which steps could someone other than our server have changed it?
2. The native stream sends structured Citations, and the adapter turns them into text. If a later feature needs to know which sources an Answer used, why should it read the native events and not parse the text the adapter wrote?
3. A local file Source has links like `handbook/leave.md#offset=10-200`. Why do we show them as code instead of hiding them, and why not as plain text?
4. The first version escaped parentheses with a backslash, and Open WebUI showed them as math. What does this tell you about testing with one Markdown parser while the real client uses another? What would you check in M09-T08?
5. A reader loses access to a Document between retrieval and the end of the Answer. What does the Open WebUI user see, and which module made that decision?
6. Which test would fail first if someone later "simplified" `web_link` to accept any address that starts with `http`? What input would it use?
