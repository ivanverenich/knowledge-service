# M09-T11 — Publish interface contract documentation

Task: [M09-T11 — Publish interface contract documentation](../curriculum/milestones/M09-product-interfaces/M09-T11-publish-interface-contract-documentation.md)

## What you will do

This lesson turns the API you built in M09 into something another person can use without reading its code. Today the service does publish an OpenAPI document at `/openapi.json`, but it says version `0.1.0` and does not say that any route needs a token. Nothing tells a client how to get a token, which requests are safe to repeat, or what an Answer stream looks like. After this lesson, a reviewed OpenAPI file is committed, an API guide shows working examples, and tests keep both true.

A concrete example. A teammate wants to list Sources from a script:

```text
Before: GET /openapi.json   -> version 0.1.0, no security on any route
        curl $API/v1/sources -> 401; how do I get a token? nothing says
        a route gains a 429 in M09-T10 -> nobody sees the contract change

After:  docs/api/openapi.json -> version 1.0.0, bearer scheme on every /v1 route,
                                 each route names the roles that may call it
        make -s token WHO=bob -> a five-minute token for the local Keycloak
        docs/api/README.md    -> curl examples, errors, paging, retries, the stream
        a route changes        -> a test fails until `make openapi` updates the file,
                                 and the file's diff shows the change in review
```

This lesson includes coding and writing. Steps 2 to 5 and 7 change code or tests. Step 6 writes the API guide, Step 8 updates two documents, Step 1 is reading, and Step 9 runs the examples and checks.

| What the task asks | Where it is done |
|---|---|
| Generate and review OpenAPI | Blocks 1 to 4; Steps 2, 3, 4 |
| SSE examples | Block 5; Step 6 (captured from a real run) and Step 7 (checked by the real stream reader) |
| Compatible protocol limitations | Step 6, section "OpenAI-compatible adapter" |
| Authentication guidance | Block 6; Steps 5 and 6 |
| Pagination, errors, idempotency guidance | Blocks 7 and 8; Step 6 |
| A consumer runs the examples without reading code | Step 9 |
| Artifacts versioned and redacted | Blocks 3 and 4; Step 7 |

Terms used in this lesson:

- **Contract**: everything a client relies on: paths, methods, fields, status codes, error codes, and behaviour such as "a second call answers 409".
- **OpenAPI document**: a JSON file that describes an HTTP API's contract in a standard shape, so tools can show it or generate client code from it. FastAPI builds one from your routes.
- **Drift**: the code and its description no longer agree, like a map drawn before a new road was built.
- **Idempotent**: sending a request twice has the same effect as sending it once, like pressing a lift button twice.
- **Security scheme**: the part of an OpenAPI document that says how a client proves who it is; here, a bearer token in the `Authorization` header.

## Before you begin

Each block below explains one decision the code depends on: what goes wrong without it, and why the fix works.

### 1. The contract changes and nobody sees it

**The situation.** In M09-T10 you added 429 to eight routes. A teammate had generated a client from `/openapi.json` a week before.

**What happens today:**

| When | You | The teammate's client | What exists |
|---|---|---|---|
| Day 1 | serve the app | downloads `/openapi.json`, generates code | the document lives only in memory of the running app |
| Day 5 | add 429 to eight routes, commit `app.py` | still has the Day 1 document | the Git diff shows Python, not the contract |
| Day 6 | review the commit | | nobody reads "the contract gained 429" anywhere |
| Day 9 | | gets a 429 it never handles, crashes | |

**The hidden fact.** FastAPI builds the OpenAPI document from your routes when someone first asks for `/openapi.json`, and keeps it only in that process's memory. It is never a file. So a change to the contract is visible only to someone who reads the Python and imagines the document.

**How bad it is here.** Today the harm is small: you are the only client. But M10 adds evaluation routes and later milestones add agents and an MCP adapter. Each change to a field or an error code would slip past review the same way.

**The fix.** Write the document to a committed file, `docs/api/openapi.json`, and add a test that fails while the file and the app differ.

```text
Before: route changes -> app.py diff only
After:  route changes -> test fails -> `make openapi` -> app.py diff + openapi.json diff
                                                       (the contract change, readable)
```

**Analogy.** A building's floor plan kept on the wall: when someone moves a wall, the plan must be redrawn before the inspector signs off.

### 2. FastAPI cannot see our token and role checks

**The situation.** `GET /v1/sources` needs a token for a user with the `content-manager` role. Open `/docs` on today's app: the route shows no lock icon and no word about roles.

**What happens today.** Each route calls `authenticate(request)` and `require(caller.roles, ...)` inside its handler. FastAPI writes the OpenAPI document from what it can see: path parameters, the body model, and dependencies declared in the function signature. A check that runs inside the function body is invisible to it.

**The hidden fact.** We check inside the handler on purpose. M07 fixed the order of checks: token, then role, then everything else, so a caller without the role learns nothing about IDs or bodies. FastAPI's own way, a `Security(HTTPBearer())` dependency, runs before the handler and answers with FastAPI's own error body when the header is missing. That would replace our `ErrorResponse` shape and the RFC 6750 `WWW-Authenticate` challenge with something else.

**How bad it is here.** A client reading the document thinks the routes are open. A code generator produces a client that sends no token.

**The fix.** Keep the checks where they are, and add the missing facts to the document after FastAPI builds it. The route table in `api_routes.py` already knows each route's Operation, so a small function, `documented`, adds:

| Added to each served `/v1` route | From |
|---|---|
| `security: [{"bearer": []}]` | every `/v1` route needs a token |
| `summary` | the row's summary, such as "Register a Source" |
| `description` naming the roles | `PERMISSIONS` in `roles.py` |

```python
# Before: FastAPI's document as it is
app = FastAPI(title="knowledge-service", redirect_slashes=False)

# After: the same document, plus what only the route table knows
def contract() -> dict[str, Any]:
    if app.openapi_schema is None:
        app.openapi_schema = documented(get_openapi(...))
    return app.openapi_schema

app.openapi = contract
```

Nothing about how requests are handled changes. Only the description of them does.

### 3. One app, one spelling of the file

**The situation.** The test compares the committed file with what the app produces now. If producing it twice could give different bytes, the test would fail at random.

**The hidden fact.** Python keeps a dictionary's keys in the order they were added, and FastAPI adds them in the order routes are declared. JSON allows any key order and any spacing. So `json.dumps` needs two fixed choices: `sort_keys=True` and `indent=2`. The prototype gave the same SHA-1 under four different hash seeds, in separate processes.

**What the test compares.** Bytes, not text. Reading with `read_text()` would quietly turn Windows line endings into `\n`, so a file saved with `\r\n` would still pass. The test reads with `read_bytes()`.

**Redaction.** The file must hold nothing about one machine. It has no `servers` entry, no `localhost`, no token, and no `/openai/v1` route. A test checks each of these.

### 4. A version that means something

**The situation.** Today the document says `0.1.0`, FastAPI's default. A client cannot tell whether the contract changed.

**The decision.** `API_VERSION = "1.0.0"` in `api_routes.py`, next to `API_PREFIX = "/v1"`. A test checks that the major number matches the prefix.

| Change | New version | Path |
|---|---|---|
| A route, field, or error code is added | `1.0.0` to `1.1.0` | still `/v1` |
| A field is removed or an error code renamed | `2.0.0` | new `/v2`, while `/v1` keeps working |

The test cannot tell whether you bumped the minor number for an addition. That stays a review rule, and the `openapi.json` diff is what the reviewer reads to apply it.

### 5. Examples in a guide can lie

**The situation.** The guide shows `curl -s "$API/v1/job-decisions"` and a complete Answer stream. Next month someone renames a route, or the stream gains a new event.

**The hidden fact.** Markdown is never run. A wrong example looks exactly like a right one until a reader pastes it and it fails.

**The fix.** The tests read the guide and check it against the real code:

| What the guide shows | What the test does |
|---|---|
| The route table | parses every row, however it is spaced, and compares method, path, and roles with the served routes, once each |
| Each `curl` command | finds the method and the path, and requires a real route for that method; an ID in the path must be a `$VARIABLE`, so `/v1/sources/enable` cannot pass as `/v1/sources/{source_id}` |
| The answer stream | feeds it to `AnswerEventReader`, the same reader the tests use for the server, and requires an answered stream with version `"2"` |
| The error stream | requires a failed stream, version `"2"`, `"retry":"caller"` |
| The error body | requires the exact code and message the service sends without a token |

An independent review attacked the first version of these tests. Wrong roles, a duplicate row, single-quoted URLs, and a wrong method all passed then. Each of those attacks now fails a named test; Step 9 shows how to repeat a few.

### 6. A token for `curl`

**The situation.** A consumer wants to run `curl` against the local API as bob.

**The hidden fact.** The local Keycloak realm has no password grant: `directAccessGrantsEnabled` is false for the `open-webui` client. The only way in is the browser login, where Keycloak shows a form and redirects back with a code. The integration tests already script that login in `tests/keycloak_flow.py`.

**The decision.** `scripts/local_token.py` reuses that helper and prints only the access token, so `TOKEN="$(make -s token WHO=bob)"` works. Errors go to stderr and never include a password.

Two traps the prototype hit:

- `USER` is already your login name in the shell.
- GNU make predefines `AS = as`, the assembler, so `AS ?= alice` never applies and `make token` would log in as a user named `as`.

The variable is therefore `WHO`. The value is quoted in the recipe, so `WHO='bob; echo hi'` reaches the script as one strange name, not as a second command.

### 7. Safe to repeat, without an Idempotency-Key

**The situation.** A client's request times out. It does not know whether the service did the work.

| Request that timed out | Client sends it again | Result |
|---|---|---|
| `POST /v1/questions` | a second Question | two Answers, two paid model calls, two audit records |
| `POST /v1/sources/{id}/synchronizations` | a second start | 200 with the Job already open; nothing new queued |
| `POST /v1/sources` | the same body | 409 `source_exists`; nothing created twice |
| `PUT .../feedback` with `up` | the same rating | 200; nothing written, no second audit record |

**The hidden fact.** The service has no `Idempotency-Key` header and remembers no request. Each route is safe or unsafe to repeat because of what it does: synchronizations look for an open Job first, Sources have a unique kind and location, a rating is an upsert that skips an unchanged value.

**The decision.** The guide's route table gets a "Repeat" column that says this per route. It does not invent a key the service does not honour.

### 8. Retrying a Job twice is not safe

**The situation.** carol retries a failed Job and the response times out.

**What happens.** Retry reopens the same Job; it does not make a new one. While the Job is queued or running, a second retry answers 409. If the worker has already run it and it failed again, a second retry reopens it once more.

**The decision.** The table says "Not safe", and the guide tells the administrator to check `GET /v1/job-decisions` first. `GET /v1/jobs/{job_id}` is no help to carol: it needs the `content-manager` role, which she does not have. The review caught the first draft's advice to "read the Job instead".

### Known limits

- **No Conversation IDs yet.** `POST /v1/questions` stores no Conversation, so a client cannot get the IDs the delete and rating routes need. The guide says so.
- **Scripts are not type-checked.** Pyright's `include` is `src` and `tests`. `scripts/local_token.py` imports the untyped test helper through `sys.path`, which strict mode would reject. Ruff still checks it.
- **The token script borrows a test helper.** It works only from a full checkout, which is the only place the local Keycloak exists anyway.

## Step 1 — Read and predict

**No coding in this step.** You look at the contract as a stranger would and write down what is missing. The later steps fix exactly these gaps.

Start the local stack (`make keycloak-up`, `make redis-up`, `make demo-db`, `make api`), then:

```bash
curl -s http://127.0.0.1:8000/openapi.json | python3 -m json.tool | head -20
curl -s http://127.0.0.1:8000/openapi.json | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['info']); print(d['paths']['/v1/sources']['post'].get('security'), d['paths']['/v1/sources']['post']['summary'])"
```

Expected: `{'title': 'knowledge-service', 'version': '0.1.0'}`, then `None Register Source`.

Open `http://127.0.0.1:8000/docs` in a browser. Write down three predictions:

1. Which route will the generated file list first, and why? (Hint: `sort_keys`.)
2. After Step 3, what will `/docs` show next to each `/v1` route?
3. If you add a field to `SourceView` and forget `make openapi`, which test fails, and what does its message tell you to do?

## Step 2 — Teach the document what the route table knows

**Coding step.** Edit `src/knowledge_service/api_routes.py`.

**In plain words.** This adds the contract's version and a function that takes FastAPI's document and fills in what FastAPI cannot see. For each route the service serves, it marks that a token is needed, copies the summary from the route table, and names the roles allowed to call it. If a served route has no role that may call it, it refuses, so a broken table cannot produce a document that says "allowed for: nobody".

| What | Holds or does |
|---|---|
| `API_VERSION` | `"1.0.0"`; the major number matches `API_PREFIX` |
| `BEARER` | the name of the security scheme in the document |
| `documented(document)` | adds the scheme, and per served route the security, summary, and roles; raises `ValueError` when no role permits a route |

Change the imports at the top:

```python
from enum import StrEnum
from typing import Any

from knowledge_service.roles import PERMISSIONS, Operation
```

Add the two constants right under `API_PREFIX = "/v1"`:

```python
# The version of the published contract. Its major number is the one in
# API_PREFIX. Raise the minor number for an added route, field, or error
# code; anything that breaks a working client needs a new major and prefix.
API_VERSION = "1.0.0"
# The name of the bearer token scheme in the OpenAPI document.
BEARER = "bearer"
```

Add `documented` right after `served_routes`:

```python
def documented(document: dict[str, Any]) -> dict[str, Any]:
    """FastAPI's OpenAPI `document`, plus what only the route table knows.

    Each route checks its token and role inside its handler, so FastAPI
    cannot see either. Every served route gets the bearer scheme, the
    summary from its row, and the Application Roles that permit its
    Operation. A served route missing from `document` raises `KeyError`,
    and one whose Operation no role permits raises `ValueError`.
    """
    components: dict[str, Any] = document.setdefault("components", {})
    components["securitySchemes"] = {
        BEARER: {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
    }
    for route in served_routes():
        operation: dict[str, Any] = document["paths"][route.path][route.method.lower()]
        roles = ", ".join(
            f"`{role}`"
            for role, operations in PERMISSIONS.items()
            if route.operation in operations
        )
        if not roles:
            raise ValueError(f"no role permits {route.operation}")
        operation["summary"] = route.summary
        operation["description"] = (
            f"Needs a bearer token with a role that permits `{route.operation}`: "
            f"{roles}."
        )
        operation["security"] = [{BEARER: []}]
    return document
```

`document["paths"][route.path][route.method.lower()]` raises `KeyError` for a served route the app does not have. That is deliberate: `test_api_routes.py` already fails for that case, and a crash is louder than a silently incomplete document.

**Check.** `uv run python -c "from knowledge_service.api_routes import API_VERSION; print(API_VERSION)"` prints `1.0.0`.

## Step 3 — Serve the enriched document

**Coding step.** Edit `src/knowledge_service/app.py`.

**In plain words.** This gives the app its real version and a one-line description, and makes it serve the enriched document instead of FastAPI's plain one. The document is built once, on the first request for it, and kept. Request handling does not change at all.

Add two imports next to the existing FastAPI and `answering.streaming` imports:

```python
from fastapi.openapi.utils import get_openapi
```

```python
from knowledge_service.api_routes import API_VERSION, documented
```

Add the description right above `# Where the OpenAI-compatible adapter lives`:

```python
# The first lines of the OpenAPI document; the guide holds the rest.
API_DESCRIPTION = (
    "The native API of the knowledge service. Authentication, errors, "
    "pagination, retries, and the Answer stream are described in "
    "docs/api/README.md in the repository."
)
```

In `create_app`, replace the `app = FastAPI(...)` line and add `contract` right after `offered_model`:

```python
    app = FastAPI(
        title="knowledge-service",
        version=API_VERSION,
        description=API_DESCRIPTION,
        redirect_slashes=False,
    )
    offered_model = compatible_model or CompatibleModel()

    def contract() -> dict[str, Any]:
        """The OpenAPI document, built once, with the route table's additions."""
        if app.openapi_schema is None:
            app.openapi_schema = documented(
                get_openapi(
                    title=app.title,
                    version=app.version,
                    description=app.description,
                    routes=app.routes,
                )
            )
        return app.openapi_schema

    app.openapi = contract
```

`app.openapi = contract` replaces the method FastAPI calls for `/openapi.json` and `/docs`. FastAPI's own `openapi()` does the same caching with `app.openapi_schema`; ours only adds `documented`. Each `create_app()` makes a new `FastAPI`, so no cached document is shared between apps in tests.

**Check.** Restart `make api`, then run the second command from Step 1 again. Expected: `{'title': 'knowledge-service', 'description': '...', 'version': '1.0.0'}` and `[{'bearer': []}] Register a Source`. `/docs` now shows a lock on every `/v1` route and an "Authorize" button.

## Step 4 — Write the document to a committed file

**Coding step.** Create `src/knowledge_service/api_contract.py` and `scripts/export_openapi.py`, and add a `make openapi` target.

**In plain words.** The first file turns the app's document into text in one fixed spelling, so the same app always gives the same bytes. The script writes that text to `docs/api/openapi.json`. Afterwards you have the contract as a file in Git, where every later change shows up as a readable diff.

`api_contract.py` imports `create_app`, so it cannot live in `api_routes.py`: `app.py` imports `api_routes`, and the reverse import would be a cycle.

`src/knowledge_service/api_contract.py`:

```python
"""The native API's published contract: its OpenAPI document as a file.

`openapi_text` is the app's OpenAPI document in one fixed spelling, so the
same app always gives the same bytes. `scripts/export_openapi.py` writes it
to `OPENAPI_FILE`, and a test fails while the committed file differs.
"""

import json
from pathlib import Path
from typing import Final

from knowledge_service.app import create_app

# Relative to the repository root.
OPENAPI_FILE: Final = Path("docs/api/openapi.json")


def openapi_text() -> str:
    """The OpenAPI document as committed: sorted keys, two-space indent."""
    document = create_app().openapi()
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
```

`scripts/export_openapi.py`:

```python
"""Write the native API's OpenAPI document to docs/api/openapi.json."""

import sys
from pathlib import Path

from knowledge_service.api_contract import OPENAPI_FILE, openapi_text


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    target = root / OPENAPI_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(openapi_text(), encoding="utf-8")
    sys.stdout.write(f"wrote {OPENAPI_FILE}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

In the `Makefile`, add `openapi token` to the `.PHONY` line, after `open-webui-reset`. Then add this section right above `# Combined checks and git hooks`, including Step 5's `token` target now so you edit the file once:

```make
# ---------------------------------------------------------------------------
# The published API contract (M09-T11)
# ---------------------------------------------------------------------------

openapi: ## Regenerate docs/api/openapi.json from the app
	uv run python scripts/export_openapi.py

# WHO, not USER or AS: the shell sets USER to your login name, and make
# itself sets AS to the assembler. Only the token reaches stdout, so
# TOKEN="$$(make -s token WHO=bob)" works.
WHO ?= alice
token: ## Print a five-minute access token for a local user (WHO=alice, bob, or carol)
	@uv run python scripts/local_token.py '$(WHO)'
```

Run `make openapi`.

**Check.** `docs/api/openapi.json` exists, about 2,600 lines, and starts with `"components"`. Run `make openapi` again: `git status` shows no new change to the file.

## Step 5 — Print a token for `curl`

**Coding step.** Create `scripts/local_token.py`. The `make token` target is already in place from Step 4.

**In plain words.** This script logs a demo user in to the local Keycloak the way Open WebUI does, using the password saved in `deploy/keycloak/.env`, and prints only the access token. Anything that goes wrong is reported on stderr, without secrets, with a non-zero exit code. Afterwards one line gives you a token for any `curl` example.

`scripts/local_token.py`:

```python
"""Print a local Keycloak access token for one demo user, to try the API.

    TOKEN="$(uv run python scripts/local_token.py bob)"

It logs in the way Open WebUI does, with the user's password from the
Git-ignored deploy/keycloak/.env, and prints only the access token. The
token lasts five minutes. For local development only.
"""

import asyncio
import sys
from pathlib import Path

import httpx

# The login helper the integration tests use; tests/ is not a package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from keycloak_flow import SECRETS, LoginRefused, local_secrets, log_in

PASSWORDS = {
    "alice": "KS_ALICE_PASSWORD",
    "bob": "KS_BOB_PASSWORD",
    "carol": "KS_CAROL_PASSWORD",
}


class MissingSecret(Exception):
    """deploy/keycloak/.env has no value of this name."""


async def access_token(username: str) -> str:
    secrets = local_secrets(SECRETS)
    for name in (PASSWORDS[username], "KS_OPEN_WEBUI_CLIENT_SECRET"):
        if name not in secrets:
            raise MissingSecret(name)
    async with httpx.AsyncClient(timeout=10) as client:
        tokens = await log_in(
            client,
            username,
            secrets[PASSWORDS[username]],
            client_secret=secrets["KS_OPEN_WEBUI_CLIENT_SECRET"],
        )
    return tokens.access_token


def main(arguments: list[str]) -> int:
    if len(arguments) != 1 or arguments[0] not in PASSWORDS:
        sys.stderr.write("usage: local_token.py alice|bob|carol\n")
        return 2
    if not SECRETS.exists():
        sys.stderr.write("no deploy/keycloak/.env: run make keycloak-up first\n")
        return 1
    try:
        token = asyncio.run(access_token(arguments[0]))
    except MissingSecret as missing:
        sys.stderr.write(
            f"deploy/keycloak/.env has no {missing}: run make keycloak-reset\n"
        )
        return 1
    except (httpx.HTTPError, LoginRefused) as error:
        sys.stderr.write(f"login failed: {type(error).__name__}: {error}\n")
        return 1
    sys.stdout.write(f"{token}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

The import of `keycloak_flow` comes after code, which Ruff's E402 rule normally refuses. Ruff makes an exception for an import that follows a `sys.path` change, so no `noqa` comment is needed; the prototype's `noqa` was flagged as unused.

**Check.**

```bash
TOKEN="$(make -s token WHO=bob)"; echo "${#TOKEN}"
curl -s -o /dev/null -w "%{http_code}\n" "http://127.0.0.1:8000/v1/sources?limit=1" -H "Authorization: Bearer $TOKEN"
make -s token WHO=mallory; echo "exit $?"
```

Expected: a number over 1,000, then `200`, then `usage: local_token.py alice|bob|carol` and `exit 2`.

**Warning.** `make token` runs `uv run`. If you work in a Git worktree that shares the main checkout's `.venv`, `uv run` points the shared install at the worktree. Run `uv sync --locked` in the main checkout afterwards.

## Step 6 — Write the API guide

**No coding in this step.** You write `docs/api/README.md`, the guide a consumer reads, and capture one real Answer stream for it.

The guide follows the order a newcomer needs: run it, authenticate, the routes, errors, paging, limits, Sources, streaming, the compatible adapter, known limits, and how the contract stays current. Four parts are checked by Step 7, so keep their exact form:

- the route table rows: `` | `METHOD` | `/v1/path` | roles | Repeat | ``, with roles exactly as `documented` writes them;
- every request as a `curl` command inside a `bash` block, with the base URL as `"$API..."` and IDs as `$VARIABLES`;
- the three marked examples, each a `<!-- example: name -->` line followed directly by its fence;
- no Markdown links to `openapi.json`: the documentation check also reads this lesson file, where such a link would not resolve, so the guide names the file in backticks.

Capture your own answer stream from the demo corpus. This is one paid Question, well under one cent:

```bash
API=http://127.0.0.1:8000
TOKEN="$(make -s token WHO=alice)"
curl -s -N -X POST "$API/v1/questions" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "X-Request-ID: 3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34" \
  -d '{"text":"How long does a VPN session last?"}'
```

Paste what it prints under `<!-- example: answer-stream -->`, without the final blank line. Your text pieces, IDs, and token counts will differ from the guide below; that is expected, and Step 7's test reads whatever real stream you paste.

The error-stream example cannot be captured on demand without breaking a service mid-answer. It was produced by the server's own `AnswerEventWriter` for a dependency failure, so its bytes are exactly what the server sends.

`docs/api/README.md`:

````markdown
# Knowledge service API guide

This guide is for a client of the knowledge service: a script, a web app, or
an OpenAI-compatible tool. It shows how to call the API on a local
deployment without reading the service's code.

The machine-readable contract is `openapi.json` next to this guide, the OpenAPI
3.1 document of the native API, version `1.0.0`. The running service also
serves it at `/openapi.json`, with a browsable view at `/docs`. This guide
adds what OpenAPI cannot say well: how to get a token, which requests are
safe to repeat, how an Answer streams, and what the OpenAI-compatible
adapter does not support.

## Run it locally

The API needs Keycloak for tokens, PostgreSQL with the demo corpus, and
Redis for rate limits. From the repository root:

```bash
make keycloak-up
make redis-up
make demo-db
make api
```

The API listens on `http://127.0.0.1:8000`. Every example below uses two
shell variables:

```bash
API=http://127.0.0.1:8000
TOKEN="$(make -s token WHO=alice)"
```

`curl -s "$API/health/ready"` answers `{"status":"ready"}` when the service
can reach its database. The health routes need no token.

## Authentication

Every route under `/v1` needs an access token from the local Keycloak in the
`Authorization: Bearer <token>` header. `make -s token WHO=<user>` logs a
demo user in and prints only the token. A token lasts five minutes; get a
new one when a request answers 401.

| User | Application Roles | Can call |
|---|---|---|
| `alice` | `user` | Questions, own Conversations and ratings |
| `bob` | `user`, `content-manager` | the above, plus Sources and synchronizations |
| `carol` | `user`, `administrator` | the above for users, plus Job decisions |

For a route that exists, the service checks each request in a fixed
order: the token, then the role, then the rate limit for routes that change
something, then the IDs and the body. So a caller without the role gets 403
even for a malformed ID, and learns nothing about the ID. A path or method
the API does not have answers 404 or 405 before any token check.

| Problem | Status | `code` | Extra header |
|---|---|---|---|
| No token | 401 | `unauthenticated` | `WWW-Authenticate: Bearer` |
| Expired, forged, or wrong-issuer token | 401 | `unauthenticated` | `WWW-Authenticate: Bearer error="invalid_token"` |
| Malformed `Authorization` header, or two of them | 400 | `invalid_request` | `WWW-Authenticate: Bearer error="invalid_request"` |
| Valid token, but no role permits the route | 403 | `forbidden` | none: another token for the same user has the same roles |
| Keycloak cannot be reached to check the token | 503 | `dependency_unavailable` | `Retry-After` |

## Routes

Each row is one route the service serves today. "Repeat" says what happens
when a client sends the same request twice, for example after a timeout.

| Method | Path | Role | Repeat |
|---|---|---|---|
| `POST` | `/v1/questions` | `user` | Not safe: each call is a new Answer and a new paid model call |
| `DELETE` | `/v1/conversations/{conversation_id}` | `user` | Safe: always 204, whether it existed or not |
| `PUT` | `/v1/conversations/{conversation_id}/messages/{message_id}/feedback` | `user` | Safe: the same rating twice changes nothing |
| `DELETE` | `/v1/conversations/{conversation_id}/messages/{message_id}/feedback` | `user` | Safe: 204 whether or not there was a rating |
| `GET` | `/v1/jobs/{job_id}` | `content-manager` | Safe: reads only |
| `GET` | `/v1/job-decisions` | `administrator` | Safe: reads only |
| `POST` | `/v1/jobs/{job_id}/retry` | `administrator` | Not safe: while the Job is queued or running a second call answers 409, but once it has failed again a second call runs it again |
| `POST` | `/v1/jobs/{job_id}/cancel` | `administrator` | Safe: a second call answers 409 `decision_not_allowed` and changes nothing |
| `GET` | `/v1/sources` | `content-manager` | Safe: reads only |
| `POST` | `/v1/sources` | `content-manager` | Safe: the second call answers 409 `source_exists` and creates nothing |
| `GET` | `/v1/sources/{source_id}` | `content-manager` | Safe: reads only |
| `PATCH` | `/v1/sources/{source_id}` | `content-manager` | Safe: the same body gives the same Source |
| `POST` | `/v1/sources/{source_id}/enable` | `content-manager` | Safe: an enabled Source stays enabled |
| `POST` | `/v1/sources/{source_id}/disable` | `content-manager` | Safe: a disabled Source stays disabled |
| `POST` | `/v1/sources/{source_id}/synchronizations` | `content-manager` | Safe: 202 when it queues a Job, 200 with the open Job when one is already open |
| `GET` | `/v1/sources/{source_id}/synchronizations` | `content-manager` | Safe: reads only |

The service has no `Idempotency-Key` header. The routes are safe to repeat
because of what they do, as the table says, not because the service
remembers a request.

Before repeating a retry, check `GET /v1/job-decisions`: a Job listed
there has failed for good and waits for a decision.

IDs are UUIDs spelled `xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`, in lowercase
or uppercase hex digits. Any other spelling, such as one in braces, with a
`urn:uuid:` prefix, or without dashes, answers 422.

## Errors

Every error from a `/v1` route has one JSON shape: a `code` for programs, a
`message` for people, and the `request_id` of the request.

<!-- example: error-body -->
```json
{"code":"unauthenticated","message":"A valid access token is required","request_id":"85021c8f-1af4-4be4-8fa8-b6f573d8ef98"}
```

Send your own `X-Request-ID` header, a UUID, to choose the request ID; the
service uses it in the error, the Answer stream, and its logs. Without
one, the service makes one up. Messages are fixed text and never repeat a
value from the request.

| Status | `code` values | Meaning | What to do |
|---|---|---|---|
| 400 | `invalid_request` | The `Authorization` header is malformed | Fix the header |
| 401 | `unauthenticated` | No valid token | Get a new token |
| 403 | `forbidden` | No role of the caller permits this route | Do not retry |
| 404 | `source_not_found`, `job_not_found`, `answer_not_found`, `not_found` | Nothing with this ID, or no such path | Do not retry |
| 405 | `method_not_allowed` | The path exists, the method does not | Fix the method |
| 409 | `source_exists`, `source_needs_repair`, `source_disabled`, `job_already_open`, `job_running`, `decision_not_allowed` | The request does not fit the resource's current state | Read the resource, then decide |
| 413 | `request_too_large` | The body is over 64 KiB | Send less |
| 422 | `validation_error`, `invalid_source_settings` | A body, ID, or page parameter is not valid | Fix the request |
| 429 | `rate_limited`, `capacity_exceeded` | Too many requests, or the service is at capacity | Wait `Retry-After` seconds |
| 500 | `internal_error` | A defect in the service | Report the `request_id` |
| 503 | `dependency_unavailable`, `answering_unavailable`, `sources_unavailable`, `jobs_unavailable`, `conversations_unavailable`, `feedback_unavailable` | A service it needs is down | Wait `Retry-After` seconds when given |

A 404 never tells another user's resource from a missing one. For example,
`answer_not_found` is the same for a made-up ID, a deleted Answer, and
another user's Answer.

Retry only a 429 or a 503, and only after the `Retry-After` header's
seconds. A Question is paid work, so a client that retries every error
spends money on requests that cannot succeed.

## Pagination

Every `GET` of a list pages the same way. It takes `limit`, 1 to 100 and 50
by default, and `cursor`. It answers `{"items": [...], "next_cursor": ...}`,
newest first.

```bash
TOKEN="$(make -s token WHO=bob)"
curl -s "$API/v1/sources?limit=1" -H "Authorization: Bearer $TOKEN"
```

Pass `next_cursor` back as `cursor` for the next page; the last page has
`"next_cursor": null`. The cursor marks the last item of the page, so no
item is shown twice and no item that existed when you started is skipped.
An item added while you page is newer than your first page, so it appears
only when you start again from the first page. Treat the
cursor as opaque text: an edited one answers 422. Any other query
parameter, even `Limit`, and a parameter given twice also answer 422.

## Rate limits

Each user has an allowance per kind of work, counted by the user in the
token, never by address or token. Reading routes are not limited.

| Work | Routes | Burst, then |
|---|---|---|
| Questions | `POST /v1/questions`, `POST /openai/v1/chat/completions` | 5, then 1 every 6 seconds |
| Own Conversations | `DELETE` a Conversation, `PUT` and `DELETE` a rating | 30, then 1 every second |
| Sources | `POST`, `PATCH`, enable, disable | 10, then 1 every 6 seconds |
| Synchronizations | `POST /v1/sources/{source_id}/synchronizations` | 3, then 1 every 20 seconds |
| Job decisions | retry, cancel | 10, then 1 every 6 seconds |

Over the limit, the answer is 429 `rate_limited` with `Retry-After` in
whole seconds. The native and the compatible Questions share one allowance.
When Redis is down, limited routes answer 503 rather than run unlimited.

## Sources and synchronizations

Register a local folder as a Source (as `bob`). Its items are readable by
nobody until you name readers:

```bash
curl -s -X POST "$API/v1/sources" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"kind":"local_directory","location":"/srv/handbook","display_name":"Handbook","default_principals":["group:engineering"]}'
```

It answers 201 with the Source and a `Location` header. `kind` is
`local_directory` or `confluence`; a body with an unknown field or a value
of the wrong JSON type answers 422. A principal is `user:<id>` or
`group:<id>` in the Source's own names; the worker's principal directory
maps them to Keycloak users and groups, and the demo's maps
`group:engineering` to `/engineering`. Take the `source_id` from the answer:

```bash
SOURCE_ID=<source_id from the answer>
curl -s -X PATCH "$API/v1/sources/$SOURCE_ID" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"display_name":"Engineering handbook"}'
curl -s -X POST "$API/v1/sources/$SOURCE_ID/synchronizations" -H "Authorization: Bearer $TOKEN"
```

A field left out of a `PATCH` keeps its value; `kind` and `location` never
change. Starting a synchronization answers 202 with the new Job and a
`Location: /v1/jobs/<job_id>` header, or 200 with the Job already open.
Follow the Job and the Source's history:

```bash
JOB_ID=<job_id from the answer>
curl -s "$API/v1/jobs/$JOB_ID" -H "Authorization: Bearer $TOKEN"
curl -s "$API/v1/sources/$SOURCE_ID/synchronizations" -H "Authorization: Bearer $TOKEN"
```

A Job stays `queued` until a worker runs it (`make worker`). An
administrator decides about a Job that failed for good:

```bash
TOKEN="$(make -s token WHO=carol)"
curl -s "$API/v1/job-decisions" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$API/v1/jobs/$JOB_ID/retry" -H "Authorization: Bearer $TOKEN"
```

## Streaming Answers

`POST /v1/questions` answers with Server-Sent Events (SSE): a response that
stays open and sends events one by one as the Answer is written. Use
`curl -N`, which prints each event as it arrives.

```bash
TOKEN="$(make -s token WHO=alice)"
curl -s -N -X POST "$API/v1/questions" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "X-Request-ID: 3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34" \
  -d '{"text":"How long does a VPN session last?"}'
```

This is a real stream from the demo corpus:

<!-- example: answer-stream -->
```text
id: 0
event: metadata
data: {"version":"2","request_id":"3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34"}

id: 1
event: text_delta
data: {"text":"VPN"}

id: 2
event: text_delta
data: {"text":" sessions"}

id: 3
event: text_delta
data: {"text":" last"}

id: 4
event: text_delta
data: {"text":" "}

id: 5
event: text_delta
data: {"text":"12"}

id: 6
event: text_delta
data: {"text":" hours"}

id: 7
event: text_delta
data: {"text":" before"}

id: 8
event: text_delta
data: {"text":" disconnect"}

id: 9
event: text_delta
data: {"text":"ing"}

id: 10
event: text_delta
data: {"text":"."}

id: 11
event: checking
data: {}

id: 12
event: citation
data: {"evidence_id":"Edfad9e3e","document_id":"01a23188-768d-750c-9b01-9d9a4ff82796","title":"vpn-access (all staff)","heading_path":"VPN access (all staff)","source_link":"vpn-access (all staff).md#offset=0-417","excerpt":"VPN access (all staff) Every employee connects to the office network through the company VPN. Install the VPN client from the self-service portal, then sign in with your work account. The VPN…"}

id: 13
event: usage
data: {"input_tokens":526,"output_tokens":42,"total_tokens":568}

id: 14
event: completion
data: {"decision":"answer","reason":null,"message":null,"policy_version":"1"}
```

The events always come in this order:

| Event | How many | What it holds |
|---|---|---|
| `metadata` | exactly 1, first | the protocol `version` (`"2"`) and the `request_id` |
| `text_delta` | any | a piece of the Answer's text; joined, the pieces are the text |
| `checking` | at most 1 | nothing: the model is done and the server is checking its reply |
| `citation` | any | one source of the Answer: Document, title, heading, link, excerpt |
| `usage` | at most 1 | the token counts of the model calls |
| `completion` or `error` | exactly 1, last | how the stream ended |

A client must follow four rules:

- **Check the version.** Stop at a `metadata` version you do not know.
- **Wait for the last event.** `completion` with `"decision":"answer"`
  keeps the text and the Citations. `completion` with `"decision":"abstain"`
  means the sources did not support an Answer: show its `message` instead
  of any streamed text. A stream that stops without `completion` or
  `error` was cut off; treat it as failed.
- **Replace the text on an error.** Text may have arrived before the
  failure. Show the error's `message` instead.
- **Retry only when the error says so.** `"retry":"caller"` means asking
  again may work; `"retry":"none"` means it will not.

A failure after the stream began cannot change the HTTP status, which is
already 200, so it arrives as the last event:

<!-- example: error-stream -->
```text
id: 0
event: metadata
data: {"version":"2","request_id":"6f1c2b8e-4d3a-4b5e-9c7d-2a1b3c4d5e6f"}

id: 1
event: error
data: {"code":"dependency_unavailable","message":"A required service is unavailable","retry":"caller"}
```

A failure before the stream began is an ordinary JSON error with its
status, such as 503 with `Retry-After`.

To cancel an Answer, close the connection. The server stops the model
within seconds and records the Question as cancelled. A stream cannot be
resumed: the event IDs exist to spot a gap, and the server ignores
`Last-Event-ID`. Asking again is a new Question, a new paid model call, and
a new audit record.

## OpenAI-compatible adapter

Tools that speak OpenAI's Chat Completions protocol, such as Open WebUI or
the `openai` Python client, use the base URL `$API/openai/v1` with the same
Keycloak token as the API key. Only the `user` role is needed.

```bash
TOKEN="$(make -s token WHO=alice)"
curl -s "$API/openai/v1/models" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$API/openai/v1/chat/completions" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"model":"knowledge-base","messages":[{"role":"user","content":"How long does a VPN session last?"}]}'
```

The model list holds one virtual model, `knowledge-base`. The adapter is
not in `openapi.json`: it follows OpenAI's protocol, not the
native one. What it does not support:

- **Generation settings.** Only `model`, `messages`, `stream`,
  `stream_options.include_usage`, and `n: 1` are accepted. Any other
  parameter, such as `temperature`, `max_tokens`, or `tools`, answers 400
  `unsupported_parameter` with the parameter's name. It is never ignored
  silently.
- **System, developer, and tool messages.** Only `user` and `assistant`
  messages are accepted.
- **Large chats.** The body is capped at 1 MiB; a larger one answers 413.
- **Chat history.** The newest `user` message is the Question, 1 to 4,000
  characters. Earlier messages are checked for shape and size and then
  dropped: each request is answered on its own.
- **Structured Citations.** The Citations are a Markdown list headed
  "Sources" or "Джерела" at the end of the Answer's text. A program that
  needs them as data should use the native stream.
- **Streaming as you go.** With `"stream": true`, the text arrives only
  after the server has checked it, so the first words come later than on
  the native stream. The stream ends with `data: [DONE]`; a failure ends it
  with `data: {"error": {...}}` and no `[DONE]`.

Errors here have OpenAI's shape, `{"error": {"message", "type", "param",
"code"}}`. Token, role, rate-limit, and outage errors keep the native codes,
such as `unauthenticated` or `rate_limited`. A chat request the adapter
cannot translate has codes of its own: `unsupported_parameter`,
`unsupported_message_role`, `invalid_question`, and `invalid_request`, each
400, and `model_not_found`, 404. `param` names the field at fault. The
request ID travels in the `X-Request-ID` response header, because OpenAI's
body has no field for it:

```json
{"error":{"message":"This parameter is not supported","type":"invalid_request_error","param":"temperature","code":"unsupported_parameter"}}
```

## Known limits

- **No Conversations through the API yet.** `POST /v1/questions` answers a
  single Question and stores no Conversation. The routes that delete a
  Conversation or rate an Answer work, but no served route returns those
  IDs yet; the planned `GET /v1/conversations` routes will.
- **No request deduplication.** Without an `Idempotency-Key`, a client that
  repeats a Question after a timeout pays for two Answers.
- **Five-minute tokens.** The local realm issues short tokens and no
  token suitable for long scripts; get a new one per run.
- **Local only.** These steps use the development Keycloak and plain HTTP
  on `127.0.0.1`. A deployed service needs HTTPS and its own identity
  provider.

## Keeping the contract current

`openapi.json` is generated from the running app's routes and
committed. After changing a route, a request or response field, or an error,
run `make openapi` and commit the new file with the change. A test fails
while the committed file differs from what the app produces, so the diff of
`openapi.json` in review shows exactly how the contract moved.

The version in the document follows one rule. An added route, field, or
error code raises the minor number, `1.0.0` to `1.1.0`. A change that
breaks a working client, such as a removed field or a renamed code, needs a
new major version under a new path prefix, `/v2`, while `/v1` keeps
working.
````

**Check.** `make docs-check` passes. Read the guide once as a stranger: could you call `GET /v1/sources` from it alone?

## Step 7 — Test the contract and the guide

**Coding step.** Create `tests/test_api_contract.py`.

**In plain words.** These tests keep the file and the guide honest. They check that the committed OpenAPI file is exactly what the app produces now, that every route says it needs a token and which roles may call it, and that the file names no machine. Then they read the guide: the route table must list each served route once with its roles, every `curl` must name a real route with a method it allows, and the example streams and error body must be what the real reader and the real error code produce.

| Test group | Fails when |
|---|---|
| The OpenAPI file | the app changed and `make openapi` was not run; the version and `/v1` disagree; a route lacks the bearer scheme, its summary, or its roles; a public route claims security; a host or the adapter appears |
| The guide's table | a served route is missing, listed twice, listed with the wrong roles, or a route is listed that is not served |
| The guide's requests | a path or method does not exist, an ID is not a `$VARIABLE`, or a URL sits outside a `curl` command |
| The guide's examples | the answer stream is not a complete answered version `"2"` stream; the error stream is not version `"2"` with `"retry":"caller"`; the error body differs from what the service sends |

`tests/test_api_contract.py`:

```python
"""The published API contract: the committed OpenAPI file and the API guide.

The OpenAPI file must be exactly what the app produces, so a change to a
route, a field, or an error shows up as a diff in review. The guide must
list every served route once with the roles that may call it, its example
requests must name real routes with a method they allow, and its example
streams and error body must be ones a client reads as the guide says.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from knowledge_service import api_routes
from knowledge_service.answering.events import AnswerEventReader, StreamOutcome
from knowledge_service.api_contract import OPENAPI_FILE, openapi_text
from knowledge_service.api_routes import (
    API_PREFIX,
    API_VERSION,
    BEARER,
    Route,
    documented,
    served_routes,
)
from knowledge_service.app import COMPATIBLE_PREFIX, not_authenticated_refusal
from knowledge_service.contracts import ErrorResponse
from knowledge_service.identity.context import AuthenticationError
from knowledge_service.roles import PERMISSIONS

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs/api/README.md"
COMMITTED = (ROOT / OPENAPI_FILE).read_bytes()
DOCUMENT: dict[str, Any] = json.loads(COMMITTED)
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
# Any table row whose first cell is a method, however it is spaced or quoted.
TABLE_ROW = re.compile(r"^\|\s*`?([A-Z]+)`?\s*\|\s*`?(/[^`|\s]*)`?\s*\|([^|]*)\|")
# A request in an example, in any quoting: "$API/...", '$API/...', ${API}/...
EXAMPLE_URL = re.compile(r"""["']?\$\{?API\}?(/[^"'?\s]*)""")
METHOD_FLAG = re.compile(r"-X\s+([A-Z]+)")
BASH_BLOCK = re.compile(r"```bash\n(.*?)```", re.DOTALL)
COMPATIBLE_ROUTES = {
    ("GET", f"{COMPATIBLE_PREFIX}/models"),
    ("POST", f"{COMPATIBLE_PREFIX}/chat/completions"),
}


def guide() -> str:
    return GUIDE.read_text(encoding="utf-8")


def example(name: str) -> str:
    """The fenced block right after `<!-- example: name -->` in the guide."""
    lines = guide().splitlines()
    start = lines.index(f"<!-- example: {name} -->")
    assert lines[start + 1].startswith("```"), name
    end = lines.index("```", start + 2)
    return "\n".join(lines[start + 2 : end])


def events(text: str) -> list[tuple[str, dict[str, Any]]]:
    """Each event of an example stream as its name and data."""
    parsed: list[tuple[str, dict[str, Any]]] = []
    for block in text.split("\n\n"):
        _, name, data = block.split("\n")
        parsed.append(
            (name.removeprefix("event: "), json.loads(data.removeprefix("data: ")))
        )
    return parsed


def read_stream(text: str) -> AnswerEventReader:
    reader = AnswerEventReader()
    # A stream ends each event with a blank line; the fence drops the last.
    reader.feed(f"{text}\n\n".encode())
    return reader


def roles_cell(route: Route) -> str:
    return ", ".join(
        f"`{role}`"
        for role, operations in PERMISSIONS.items()
        if route.operation in operations
    )


def curl_commands() -> list[str]:
    """Every curl command in the guide's shell examples, continuations joined."""
    commands: list[str] = []
    for block in BASH_BLOCK.findall(guide()):
        joined = block.replace("\\\n", " ")
        commands += [line for line in joined.splitlines() if "curl " in line]
    return commands


def route_of(method: str, path: str) -> tuple[str, str] | None:
    """The route a request names; each `{param}` must be a `$VARIABLE`."""
    routes = [
        (verb.upper(), template)
        for template, item in DOCUMENT["paths"].items()
        for verb in item
    ]
    for verb, template in [*routes, *COMPATIBLE_ROUTES]:
        pattern = re.sub(r"\\\{[a-z_]+\\\}", r"\\$[A-Z_]+", re.escape(template))
        if verb == method and re.fullmatch(pattern, path):
            return verb, template
    return None


# --- The OpenAPI file ------------------------------------------------------------


def test_the_committed_openapi_file_is_what_the_app_produces() -> None:
    assert openapi_text().encode() == COMMITTED, "run `make openapi` and commit it"


def test_the_openapi_text_is_the_same_on_every_run() -> None:
    assert openapi_text() == openapi_text()


def test_the_contract_version_matches_the_path_prefix() -> None:
    major = API_VERSION.split(".")[0]

    assert re.fullmatch(r"\d+\.\d+\.\d+", API_VERSION)
    assert f"/v{major}" == API_PREFIX
    assert DOCUMENT["info"]["version"] == API_VERSION


def test_every_native_route_declares_the_bearer_scheme() -> None:
    schemes = DOCUMENT["components"]["securitySchemes"]

    assert schemes == {
        BEARER: {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
    }
    for route in served_routes():
        operation = DOCUMENT["paths"][route.path][route.method.lower()]
        assert operation["security"] == [{BEARER: []}], route
        assert operation["summary"] == route.summary, route
        assert operation["description"].endswith(f": {roles_cell(route)}."), route


def test_no_route_outside_v1_declares_security() -> None:
    for path, item in DOCUMENT["paths"].items():
        if not path.startswith(f"{API_PREFIX}/"):
            for operation in item.values():
                assert "security" not in operation, path


def test_a_served_route_no_role_permits_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    route = served_routes()[0]
    nobody = {role: ops - {route.operation} for role, ops in PERMISSIONS.items()}
    monkeypatch.setattr(api_routes, "PERMISSIONS", nobody)

    with pytest.raises(ValueError, match="no role permits"):
        documented({"paths": {route.path: {route.method.lower(): {}}}})


def test_the_file_names_no_host_and_no_adapter_route() -> None:
    text = COMMITTED.decode()

    assert "servers" not in DOCUMENT
    for marker in ("localhost", "127.0.0.1", COMPATIBLE_PREFIX, "Bearer ey"):
        assert marker not in text, marker


# --- The guide ---------------------------------------------------------------------


def test_the_guide_lists_each_served_route_once_with_its_roles() -> None:
    rows = [
        (match[1], match[2], match[3].strip())
        for line in guide().splitlines()
        if (match := TABLE_ROW.match(line)) and match[1] in METHODS
    ]
    expected = [
        (route.method.value, route.path, roles_cell(route)) for route in served_routes()
    ]

    assert sorted(rows) == sorted(expected)


def test_every_example_request_names_a_route_and_a_method_it_allows() -> None:
    commands = curl_commands()
    named: set[tuple[str, str]] = set()

    assert len(commands) >= 10
    for command in commands:
        method = METHOD_FLAG.search(command)
        urls = EXAMPLE_URL.findall(command)
        assert len(urls) == 1, command
        route = route_of(method[1] if method else "GET", urls[0])
        assert route is not None, command
        named.add(route)
    assert named >= COMPATIBLE_ROUTES


def test_every_api_url_in_the_guide_is_inside_a_curl_command() -> None:
    in_commands = sum(len(EXAMPLE_URL.findall(line)) for line in curl_commands())
    in_blocks = sum(
        len(EXAMPLE_URL.findall(block)) for block in BASH_BLOCK.findall(guide())
    )

    assert in_blocks == in_commands


def test_the_example_answer_stream_is_one_a_client_reads_as_answered() -> None:
    text = example("answer-stream")
    answer = read_stream(text).close()

    assert answer.outcome is StreamOutcome.ANSWERED
    assert answer.text
    assert answer.citations
    assert events(text)[0][1]["version"] == "2"


def test_the_example_error_stream_is_a_version_2_retry_by_the_caller() -> None:
    text = example("error-stream")
    answer = read_stream(text).close()
    (_, metadata), (name, error) = events(text)

    assert answer.outcome is StreamOutcome.FAILED
    assert answer.error_code == "dependency_unavailable"
    assert metadata["version"] == "2"
    assert (name, error["retry"]) == ("error", "caller")


def test_the_example_error_body_is_what_the_service_sends() -> None:
    body = ErrorResponse.model_validate_json(example("error-body"))
    refusal = not_authenticated_refusal(AuthenticationError.NONE)

    assert (body.code, body.message) == (refusal.code, refusal.message)


@pytest.mark.parametrize("name", ["answer-stream", "error-stream", "error-body"])
def test_each_example_appears_once(name: str) -> None:
    assert guide().count(f"<!-- example: {name} -->") == 1
```

Three details:

- `COMMITTED` is read when the module is imported, so the file from Step 4 must exist before this test can even load.
- `route_of` turns each `{param}` of a template into `\$[A-Z_]+`, so only a shell variable may stand for an ID.
- `test_a_served_route_no_role_permits_is_refused` swaps `PERMISSIONS` inside `api_routes` with `monkeypatch`, which puts the original back after the test.

**Check.** `uv run pytest tests/test_api_contract.py -q` gives `16 passed`.

## Step 8 — Update the documentation

**No coding in this step.** Two documents point to the new contract, and one sentence in `docs/architecture.md` about paging was wrong.

In `README.md`, under "Navigation", after the reference-project lessons line, add one list item in the same form as the lines around it: the text "API guide and OpenAPI contract", linked to `docs/api/README.md`. It is described here rather than shown, because the documentation check would read a link written in this lesson as a link from `docs/lessons/`.

In the same file, in the developer commands block, after `make open-webui-reset`:

```text
make openapi           Regenerate docs/api/openapi.json from the app
make token             Print a five-minute local access token (WHO=alice, bob, or carol)
```

In `docs/architecture.md`, the paragraph on `api_routes` says a page "never repeats or skips an item added in between". Lists are newest first, so an item added while you page sorts before your first page and this pass does not show it. Replace:

```text
which names the last item of the page, so a page never repeats or skips
an item added in between, and checks every field of one that comes back.
```

with:

```text
which names the last item of the page, and checks every field of one that
comes back. Lists are newest first, so no item repeats and none that
existed at the first page is skipped; an item added while a client pages
sorts before that first page and shows on the next pass.
```

At the end of the same paragraph, replace `native route or schema uses its field names (ADR 0004).` with:

```text
native route or schema uses its field names (ADR 0004). The routes check
tokens and roles inside their handlers, so FastAPI cannot see either;
`documented` adds them to the OpenAPI document the app serves: the bearer
scheme on every served route, the row's summary, and the roles that permit
its Operation. `API_VERSION` (`1.0.0`, its major number the one in `/v1`)
is the contract's version. `api_contract.openapi_text` writes the document
in one fixed spelling; `make openapi` saves it as `docs/api/openapi.json`,
which is committed, and a test fails while the file and the app differ.
The API guide, `docs/api/README.md`, is the consumer's view of the same
contract, and its route table and examples are tested against it.
```

**Check.** `make docs-check` prints nothing and exits 0.

## Step 9 — Run the examples and the gates, then break it on purpose

**No coding in this step** beyond temporary edits you undo. You prove the guide works for a consumer, then prove the tests notice when it stops working.

**Run the guide as a consumer.** With `make api` running, follow `docs/api/README.md` from the top, pasting commands only from it. Record in your evidence file each command and its status: health, 401 without a token, the paging example and its second page, a 422 from `?Limit=1`, one Question stream, `GET /openai/v1/models`, and the 400 `unsupported_parameter` from a chat request with `"temperature":0.2`. Running the Sources examples creates a real Source in your demo database: disable it afterwards with `POST /v1/sources/$SOURCE_ID/disable`.

**Run the gates.**

```bash
make format-check
make lint
make typecheck
make test-unit
make docs-check
make openapi && git status --short docs/api/openapi.json
```

Expected: all pass, and the last line prints nothing, because the committed file is already current.

**Break it on purpose.** Make each change, run `uv run pytest tests/test_api_contract.py -q`, note which test fails, and undo it:

| Change | Test that must fail |
|---|---|
| In `api_routes.py`, change the summary "Register a Source" to "Register a new Source" | `test_the_committed_openapi_file_is_what_the_app_produces` |
| In the guide's table, change the roles of `/v1/job-decisions` to `` `content-manager` `` | `test_the_guide_lists_each_served_route_once_with_its_roles` |
| Change `"$API/v1/job-decisions"` to `"$API/v1/sources/enable"` | `test_every_example_request_names_a_route_and_a_method_it_allows` |
| In the error stream, change `"retry":"caller"` to `"retry":"service"` | `test_the_example_error_stream_is_a_version_2_retry_by_the_caller` |
| Save `openapi.json` with Windows line endings | `test_the_committed_openapi_file_is_what_the_app_produces` |

After undoing, `git diff --stat` must show only this lesson's changes and the test file must pass again.

## Completion checklist

- [ ] `/openapi.json` and `docs/api/openapi.json` say version `1.0.0` and show the bearer scheme, summary, and roles on every `/v1` route.
- [ ] `make openapi` writes the file, and running it twice changes nothing.
- [ ] `make -s token WHO=bob` prints only a token; a wrong name exits 2.
- [ ] `docs/api/README.md` covers running locally, authentication, routes with a "Repeat" column, errors, paging, rate limits, Sources, the Answer stream with a real captured example, the compatible adapter's limits, and known limits.
- [ ] `tests/test_api_contract.py` passes, and each change in Step 9's table makes its test fail.
- [ ] `README.md` and `docs/architecture.md` are updated, including the paging sentence.
- [ ] The guide's examples were run against the local API and the results recorded.
- [ ] Format, lint, types, unit tests, and the documentation check pass.

Share your diff or any failing output, and I will review it.

## Reflection questions

1. A client has already shown its user half of an Answer when the stream ends with an `error` event. What should the client show now, and why can the server not fix this with a different HTTP status?
2. Your script sent `POST /v1/sources/{source_id}/synchronizations`, timed out, and sent it again. Then the Source was disabled between the two calls. What does each call answer, and what does the script learn?
3. The OpenAPI test compares the whole file. Imagine instead a test that only checked "every route has a 200 response". Which change from M09-T10 would that weaker test have missed?
4. The guide's examples are checked by tests, but the "Repeat" column is plain text. Which sentence in that column would you most like a test for, and what would that test do?
5. What observation would show that committing `openapi.json` was the wrong design? For example, think about how often it would change for reasons no client cares about.
