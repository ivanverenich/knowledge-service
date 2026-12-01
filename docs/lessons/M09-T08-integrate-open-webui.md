# M09-T08 — Integrate Open WebUI

Task: [M09-T08 — Integrate Open WebUI](../curriculum/milestones/M09-product-interfaces/M09-T08-integrate-open-webui.md)

Ukrainian version: [M09-T08-integrate-open-webui.uk.md](M09-T08-integrate-open-webui.uk.md)

## What you will do

This lesson puts a real chat screen in front of the service. Since M09-T04 to M09-T07 the API has spoken OpenAI's protocol at `/openai/v1`, with streaming and a list of sources. But no program has ever started the API with its real parts, so nobody could use it. Now you write the one module that builds the real API, start Open WebUI in a pinned container, and let users sign in through Keycloak and chat.

This lesson includes coding. Steps 1 to 9 and Step 11 change files; Steps 10 and 12 run things and need no code.

A concrete example of the finished lesson. Alice opens `http://localhost:3300`, clicks "Continue with Keycloak", and signs in. Open WebUI lists one model, "Knowledge base". She asks "When does the release freeze start?". The answer streams in:

````markdown
The release freeze starts every Thursday at 16:00 Kyiv time.

**Sources**

1. release\-freeze — Release freeze (` release-freeze.md#offset=0-326 `)
````

Bob asks the same question and gets "The documents do not contain enough to answer this.", because the release-freeze page is for the engineering group only. Both chats went through the same Open WebUI. The API told them apart because each chat carried its own user's Keycloak token.

| What the task asks | Where it is done |
|---|---|
| State the invariant, the expected failure, and who owns retries and authorization | Before you begin; Step 12 |
| A pinned, separate Open WebUI container | Step 6 |
| Connected only through the compatible interface | Blocks 2 and 4; Steps 6 and 8 |
| Documented admin setup and network names | Blocks 3 to 5; Steps 10 and 11 |
| A new local environment discovers the model and completes a streamed cited conversation | Steps 1 to 5 and 10 |
| Test success, boundary, and typed failure or denial cases | Steps 3, 8, and 9 |
| Evidence, gates, cost, and what would falsify the design | Step 12 |

Terms this lesson needs:

- **Composition root:** the one place in a program that picks the real parts and plugs them together. Everywhere else, code receives its parts as arguments. Think of a fuse box: every room has sockets, but only the box decides which cable feeds which socket.
- **ASGI server:** the program that listens on a port and hands each HTTP request to a Python web app. FastAPI is the app; uvicorn is the server. Without one, a FastAPI app never answers anything.
- **OIDC sign-in (code flow):** the browser goes to Keycloak's login page, the user types a password there, and Keycloak sends the browser back to the app with a one-time code. The app then swaps the code for tokens in a direct server-to-server call. PKCE is a random secret the app sends along, so a stolen code alone is useless.
- **Access token:** a signed note from Keycloak saying "this is alice, in group `/engineering`, with role `user`, for the API, valid for 5 minutes". The API checks the signature with Keycloak's public keys.
- **Refresh token:** a longer-lived token that lets the app get a new access token without asking the user to sign in again.
- **Back channel:** calls one server makes to another, which no browser sees (for example Open WebUI asking Keycloak for tokens). The **front channel** is what goes through the browser, such as the login page.
- **Docker network name:** inside Docker, containers on the same network reach each other by service name, such as `keycloak`. Inside a container, `localhost` means that container itself, not your Mac.

## Before you begin

This section explains every decision the lesson's code depends on. Each block shows a real case in this project, what goes wrong without the decision, the plain fact underneath, and the fix. The steps assume you have read it.

### 1. Nothing can chat yet: no program builds the real API

The function `create_app` in `app.py` builds the HTTP application. Every part it needs, such as who the caller is or how to answer a Question, comes in as an argument. All the tests pass fakes. But search the code: no file in `src/` calls `create_app` with the real parts, and the project has no server to run it.

What happens today if Open WebUI asks for the model list:

| Moment | Open WebUI | The API | What the user sees |
|---|---|---|---|
| 10:00:00 | Sends `GET /openai/v1/models` with alice's token | There is no API process: nothing listens on port 8000 | "No models" |
| Same, if someone wrote `create_app()` with no arguments and served it | Sends the same request | `authenticator` is `None`, so every caller check answers 503 | Still no models |

The hidden fact: `create_app` never chooses implementations itself. That keeps it easy to test, but it means somebody must write the code that does choose, exactly once. That code is the composition root.

How bad it is: the whole M09 adapter, and every native route, is unreachable outside tests. The lesson's main check, "a new local environment completes a streamed cited conversation", cannot pass.

The fix, was and became:

```python
# Was: only tests build the app, always with fakes.
app = create_app(streamer=streamer(FakeModel()), authenticator=AsAlice())
```

```python
# Became: one module builds it from configuration, for uvicorn to serve.
app = create_service()  # uvicorn --factory knowledge_service.service:create_service
```

`create_service` reads `Settings`, makes the real parts (the OIDC verifier for Keycloak, the PostgreSQL runtime, the OpenAI answer and embedding models, the audit trail), passes them to `create_app`, and closes them on shutdown. It refuses to start without an issuer or a model key, so a half-configured API never runs and answers 503 forever.

Like the fuse box above: the rooms (modules) were wired with sockets since M01. Today you install the box.

### 2. Whose token reaches the API

Open WebUI talks to our API through an "OpenAI connection": a base URL plus a way to authenticate. By default the connection holds one API key, and Open WebUI sends it as `Authorization: Bearer <key>` on every request, whoever is chatting.

What would happen with a shared key:

| Moment | Alice in Open WebUI | Bob in Open WebUI | What the API sees |
|---|---|---|---|
| 10:00 | Asks about the release freeze | | `Bearer <shared key>`: one caller for everyone |
| 10:01 | | Asks the same | The same caller. Either both read the engineering page or neither does |

The hidden fact: the API decides what a person may read only from the token in that request (M07). If Open WebUI sends the same credential for everyone, the API cannot tell alice from bob. Per-user access control would quietly turn into "whatever the key may read".

How bad it is here: our API accepts only Keycloak tokens, so a static key would simply be refused. But the tempting workaround, a long-lived token of one "service" user, would show every user that user's documents. That is exactly the cross-user leak the threat model ranks first.

The fix: Open WebUI v0.13.5 has a connection setting `auth_type`. With `system_oauth` it sends the signed-in user's own Keycloak access token. It keeps each user's tokens in its database, encrypted with `WEBUI_SECRET_KEY`, and refreshes the access token before its 5 minutes run out.

```yaml
# Was (Open WebUI's default): one key for every user
OPENAI_API_KEYS: "sk-..."
```

```yaml
# Became: each request carries the signed-in user's own token
OPENAI_API_KEYS: ""
OPENAI_API_CONFIGS: '{"0": {"enable": true, "auth_type": "system_oauth"}}'
```

The prototype checked this for real. Alice signed in at 10:39:23 and asked a second question at 10:46. Her stored session row was updated 6.5 minutes after sign-in, so Open WebUI had refreshed the token. Our API, which refuses expired tokens, answered normally.

Analogy: a shared key is a hotel master key, and `system_oauth` is each guest's own key card. The door (the API) can only tell guests apart by their cards.

### 3. One Keycloak, two addresses

Keycloak runs in its own container and is published on your Mac as `http://localhost:8180`. Every token says `"iss": "http://localhost:8180/realms/knowledge-service"`, and the API checks exactly that issuer. Open WebUI runs in another container and must talk to Keycloak too.

What happens during sign-in without a fix:

| Moment | Browser | Open WebUI container | Keycloak |
|---|---|---|---|
| 1 | Clicks "Continue with Keycloak" | Reads Keycloak's discovery document, which lists the login, token, and keys addresses | Answers: every address starts with `http://localhost:8180` |
| 2 | Goes to the login page at `localhost:8180` and signs in: works, it is the Mac's port | | Sends the browser back with a code |
| 3 | | Calls the token address `http://localhost:8180/...` to swap the code | Never reached: inside the container, `localhost` is Open WebUI itself |
| 4 | Sees a sign-in error | | |

The hidden fact: `localhost` means "this machine", and every container is its own machine. The browser and the Open WebUI container need different addresses for the same Keycloak, but tokens must still name one issuer.

How bad it is: no user can ever sign in. M07-T02 recorded this as a known gap for this lesson.

The fix has two parts. Open WebUI joins Keycloak's Docker network, `knowledge-service-keycloak_default`, where Keycloak answers as `http://keycloak:8080`. And Keycloak gets one more setting, `KC_HOSTNAME_BACKCHANNEL_DYNAMIC: "true"`. It makes the server-to-server addresses (token, keys, user info) use the address the caller used, while the login page and the issuer stay on `localhost:8180`. The discovery document, read from both sides in the prototype:

```text
Read inside Docker (http://keycloak:8080):
  issuer                  http://localhost:8180/realms/knowledge-service
  authorization_endpoint  http://localhost:8180/realms/knowledge-service/protocol/openid-connect/auth
  token_endpoint          http://keycloak:8080/realms/knowledge-service/protocol/openid-connect/token
  jwks_uri                http://keycloak:8080/realms/knowledge-service/protocol/openid-connect/certs

Read on your Mac (http://localhost:8180):
  issuer                  http://localhost:8180/realms/knowledge-service
  token_endpoint          http://localhost:8180/realms/knowledge-service/protocol/openid-connect/token
  jwks_uri                http://localhost:8180/realms/knowledge-service/protocol/openid-connect/certs
```

| Caller | Address it uses | Why |
|---|---|---|
| Browser to Open WebUI | `http://localhost:3300` | The realm's only redirect URI |
| Browser to Keycloak | `http://localhost:8180` | The issuer and the login page |
| Open WebUI to Keycloak | `http://keycloak:8080` | The back channel inside Docker |
| Open WebUI to the API | `http://host.docker.internal:8000/openai/v1` | The API runs on your Mac; Docker Desktop's name for the Mac |
| API to Keycloak | `http://localhost:8180` | The API runs on the Mac, so `localhost` works |

Analogy: an office building with a front entrance for visitors and a loading dock for deliveries. Both lead to the same company, and the company name on every letter stays the same.

### 4. Open WebUI adds its own tools, and the adapter refuses them

Since M09-T05 the adapter accepts only `model`, `messages`, `stream`, and `n`. Anything else is refused with 400 `unsupported_parameter`, naming the field. That is deliberate: silently ignoring an option, such as `temperature`, would pretend it worked.

What happened in the prototype for a chat started from the screen:

| Moment | Open WebUI | The API |
|---|---|---|
| 1 | Alice sends a message in a saved chat | |
| 2 | Builds the upstream request and adds `tools`: 24 of its own functions (`search_notes`, `create_calendar_event`, `view_chat`, ...) | |
| 3 | | Refuses: `{"error": {"param": "tools", "code": "unsupported_parameter", ...}}` |
| 4 | Shows "This parameter is not supported" in the chat | |

The hidden fact: Open WebUI v0.13.5 offers the model "builtin tools" in every saved chat, unless the model's Capabilities say otherwise. A plain `curl` test never shows this: it only happens for a chat Open WebUI has saved. The switch lives in Open WebUI's database (the model's `meta.capabilities.builtin_tools`), not in an environment variable.

How bad it is: every chat from the screen fails, while every API-level test passes.

The fix is admin setup, not code. Open WebUI's admin opens the model's settings once and clears the Capabilities, which v0.13.5 shows under "Features", "Builtin Tools" above all. Captured in the prototype before and after (message text replaced by its length):

```text
Before: {"stream": true, "model": "knowledge-base", "messages": [...], "tools": [24 functions]}
After:  {"stream": true, "model": "knowledge-base", "messages": [{"role": "user", "content": "<35 chars>"}]}
```

We do not loosen the adapter. Accepting `tools` would tell Open WebUI that our model can call them, which is false.

### 5. A user sees no model until an admin makes it public

The prototype's first chat as alice answered "Model not found". Her model list was `{"data": []}`, while carol's showed "Knowledge base".

The hidden fact: Open WebUI has its own permissions, separate from ours. The first account it creates becomes its admin; carol signed in first. A model that comes from a connection is visible only to Open WebUI admins until an admin sets its Visibility to Public.

The fix, also admin setup: sign in as carol first, then in Admin Panel, Settings, Models, "Knowledge base", set Visibility to Public. This only lets alice *pick* the model. What she may *read* is still decided by our API from her token.

### 6. Open WebUI would ask the model questions nobody typed

By default Open WebUI makes extra model calls after a reply: a chat title, tags, follow-up suggestions, and search queries. To our API each one is a real Question: an embedding call, a model call, a support check, and an audit event.

What would happen with the defaults: one user message, then a request asking for a short title for the chat, then one for tags, then one for follow-up suggestions. Each of those arrives at the API as one more Question, so one message could cost four paid Questions. The prototype never ran with the defaults; it turned them off from the start.

The fix: six settings in the Compose file turn those calls off (`ENABLE_TITLE_GENERATION` and its siblings). The prototype counted exactly two requests to `/openai/v1/chat/completions` for a two-turn chat. The chat title is simply the first question.

### 7. Open WebUI's admin could read everyone's Answers

This one was found by the adversarial review of the prototype, and it is the most serious. Open WebUI stores every chat, and a chat holds the Answers, which hold Document text.

What happened, with Open WebUI's defaults:

| Moment | Alice | Carol (Open WebUI admin, not in `/engineering`) | What the API sees |
|---|---|---|---|
| 1 | Asks about the release freeze; gets the cited Answer | | One `question.asked` for alice, allowed |
| 2, later | | Calls `GET /api/v1/chats/list/user/<alice's id>`, then opens the chat: 200 | Nothing: the API is never asked |
| 3 | | Reads "The release freeze starts every Thursday at 16:00 Kyiv time" | |

The hidden fact: the API checks grants when an Answer is *made*. A copy of that Answer stored somewhere else is outside every check we built. Open WebUI's defaults let its admin read and export every user's chats, and let any user share a chat by link.

How bad it is: carol read text her grants deny, with no API call and no audit event. It is the same cross-user leak as Block 2, through a side door. And the first draft of the threat model even claimed the opposite.

The fix, in the Compose file:

```yaml
      ENABLE_ADMIN_CHAT_ACCESS: "false"
      ENABLE_ADMIN_EXPORT: "false"
      USER_PERMISSIONS_CHAT_SHARE: "false"
      USER_PERMISSIONS_CHAT_EXPORT: "false"
      ENABLE_COMMUNITY_SHARING: "false"
```

Rechecked in the prototype afterwards: carol listing alice's chats, reading one, or exporting everything gets 401. Alice sharing a chat gets 401. Alice may still download her own chats, which is fine: they are hers.

Analogy: the bank teller checks your ID before handing you a statement. Nobody should keep photocopies of it in a drawer the branch manager can open.

### 8. Nothing embeds the Documents yet

The worker (M08-T10) synchronizes Sources and stores Chunks, but no code path gives those Chunks vectors. The vector search behind the answers only looks at Chunks with a vector from the current embedding model. So a fresh database answers every Question with "I could not find documents".

The fix for this lesson: a small seed script for a demo corpus. It registers two local Sources, synchronizes them, creates the embedding space, and embeds every Document with `publish_document_embeddings`. The first folder is public; the second is granted to the `/engineering` group, through `principal-directory.json`. Embedding these two short files costs a fraction of a cent. Running it again changes nothing and sends nothing.

### 9. Smaller findings

- **Logs.** uvicorn's loggers do not pass their lines to the root logger, so its access lines skipped the telemetry filter and printed raw. Now `create_service` calls `configure_telemetry` and routes uvicorn's loggers through it. The threat model asked the first real entry point to do exactly this.
- **Port 3300, not 3000.** Open WebUI's own default is port 3000, but a Next.js dev server holds port 3000 on your Mac, and it listens on IPv6 too: Docker could still bind `127.0.0.1:3000`, yet a browser resolves `localhost` to `::1` and lands on Next.js. So Open WebUI is published on `127.0.0.1:3300`, and the realm's redirect URI, web origin, and logout address move to `http://localhost:3300` with it (Step 4). Port 3000 now serves as the "other port" that Keycloak's redirect test must refuse.
- **The API down.** Open WebUI still lists the model from its cache, and a chat shows "Model '' was not found". It is confusing, but nothing is invented.
- **"I could not produce an answer right now."** Bob once got this instead of a plain abstention. The logs showed `defect: cited_abstention`: the model declined to answer but still cited a source, and the M06 checks refuse that reply as invalid. That is M06 behaviour, unchanged here.
- **Linux.** `host.docker.internal` reaches an API bound to 127.0.0.1 only on Docker Desktop. On Linux the API would need another bind address.
- **`&#40;` in the sources list.** M09-T07 wrote a title's parentheses as character references, which a CommonMark parser decodes. Open WebUI does not: the first chat showed `vpn-access &#40;all staff&#41;`. "Step 9, continued" writes them bare in a way that still opens no link and no math.
- **`--no-access-log` came back.** uvicorn silences its access logger by removing its handlers and its propagation; re-routing it to telemetry turned the access log on again, as `[redacted]` lines. `create_service` now leaves a logger silenced that way alone (Step 2).

## Step 1 — Settings for the issuer, and a server to run the API

**Coding step.**

**In plain words:** The API needs to know which Keycloak to trust, and it needs a program that serves it on a port. This step adds three settings and the uvicorn server. Nothing runs yet.

| What | Value | Why |
|---|---|---|
| `oidc_issuer` | none by default; `make api` passes `http://localhost:8180/realms/knowledge-service` | A token from any other issuer is refused |
| `oidc_audience` | `knowledge-service-api` | The audience the realm's mapper puts into tokens |
| `oidc_trusted_clients` | `{"open-webui"}` | The token's `azp`: the client that asked for it |
| `uvicorn>=0.55.0,<1` | a new runtime dependency | The ASGI server |

Add the dependency (this updates `pyproject.toml` and `uv.lock`):

```text
uv add "uvicorn>=0.55.0,<1"
```

In `src/knowledge_service/settings.py`, below `compatible_model_name`, add:

```python
    # The identity provider whose access tokens the API accepts
    # (`identity.oidc`); `service.create_service` refuses to start without it.
    oidc_issuer: str | None = None
    oidc_audience: str = "knowledge-service-api"
    # The clients (the token's `azp`) allowed to call on a User's behalf.
    oidc_trusted_clients: frozenset[str] = frozenset({"open-webui"})
```

Check: `uv run python -c "import uvicorn; print(uvicorn.__version__)"` prints `0.55.0` or later, and `uv run pytest tests/test_settings.py -q` still passes.

## Step 2 — The composition root

**Coding step.**

**In plain words:** This file is the running service. It reads the configuration, makes the real database pool, the Keycloak checker, and the OpenAI clients, and hands them to the existing application. When the process stops, it closes them. If the issuer or the model key is missing, it refuses to start, with a message naming the missing setting.

| Part | What it is | Why it is this one |
|---|---|---|
| `configure_telemetry` + `SERVER_LOGGERS` | Every log line, uvicorn's too, goes through the redacting JSON handler | Block 9; the threat model's demand |
| `OidcVerifier` + `Authenticator` | Checks each bearer token against the configured issuer's keys | M07; it fetches keys on first use |
| `VectorEvidenceSource` with `OpenAIEmbeddingModel` | Finds Evidence with the same model the seed script embedded with | Vectors of two models never mix |
| `OpenAIAnswerModel` | Streams the Answer | M06 |
| `PolicyFinisher(ModelSupportJudge(...))` | Checks every claim against the cited Evidence, with the same model | A real model rephrases; the word-overlap judge would refuse most real Answers |
| `ANSWER_POLICY` | No reranker threshold; every claim must be supported | No reranker is wired, so there is no calibrated score to judge |
| `CurrentCitations`, `DatabaseAuditTrail` | Recheck citations as the reader; one audit event per Question | M06-T09, M07-T14 |
| `database_ready` | `SELECT 1` within two seconds for `/health/ready` | Readiness that tells the truth |
| `lifespan` | Closes the OpenAI client, the HTTP client, and the pool | No leaked connections on restart |

Nothing connects when `create_service` runs. The pool, the HTTP client, and the OpenAI client open connections on first use. So the process starts even while PostgreSQL is down, and `/health/ready` reports it.

Create `src/knowledge_service/service.py`:

```python
"""The running service: the HTTP application built from configuration.

`create_service` is the composition root. It is the only code that picks
the real implementations: the OIDC verifier, PostgreSQL, the OpenAI
answer and embedding models. Everything else receives them through
`create_app`. Serve it with
`uvicorn --factory knowledge_service.service:create_service`.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator

import httpx
import sqlalchemy as sa
from fastapi import FastAPI
from openai import AsyncOpenAI

from knowledge_service.answering.abstention import AbstentionPolicy
from knowledge_service.answering.audit_trail import DatabaseAuditTrail
from knowledge_service.answering.conversation_store import DatabaseConversationStore
from knowledge_service.answering.current_citations import CurrentCitations
from knowledge_service.answering.openai_answering import (
    AnswerSettings,
    OpenAIAnswerModel,
)
from knowledge_service.answering.streaming import AnswerStreamer, PolicyFinisher
from knowledge_service.answering.support import ModelSupportJudge
from knowledge_service.answering.vector_evidence import VectorEvidenceSource
from knowledge_service.app import create_app
from knowledge_service.database import DatabaseRuntime, create_database_runtime
from knowledge_service.embeddings.openai_adapter import (
    OpenAIEmbeddingModel,
    OpenAIEmbeddingSettings,
)
from knowledge_service.identity.context import Authenticator, ContextPolicy
from knowledge_service.identity.oidc import OidcVerifier
from knowledge_service.job_decisions import DatabaseJobDecisions
from knowledge_service.job_reporting import DatabaseJobReports
from knowledge_service.settings import Settings
from knowledge_service.source_administration import DatabaseSourceAdministration
from knowledge_service.synchronization_administration import (
    DatabaseSynchronizations,
)
from knowledge_service.telemetry import configure_telemetry

logger = logging.getLogger(__name__)

# Every claim of an Answer must be supported by its cited Evidence.
ANSWER_POLICY = AbstentionPolicy(
    reranker=None, min_top_score=None, min_supported_share=1.0
)
READINESS_TIMEOUT_SECONDS = 2.0
# uvicorn's loggers keep their own handlers and do not propagate, so their
# lines would skip the telemetry filter.
SERVER_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


class ServiceConfigurationError(RuntimeError):
    """The service cannot start with this configuration."""


def create_service(settings: Settings | None = None) -> FastAPI:
    """The application with its real dependencies, closed on shutdown.

    Nothing here connects yet: the database pool, the HTTP client, and the
    OpenAI client open their connections on first use, so the process
    starts even while a dependency is down, and `/health/ready` says so.
    """
    settings = settings or Settings()
    configure_telemetry(settings)
    for name in SERVER_LOGGERS:
        server_logger = logging.getLogger(name)
        # Silenced on purpose, as `--no-access-log` does: keep it silent.
        if not server_logger.handlers and not server_logger.propagate:
            continue
        server_logger.handlers.clear()
        server_logger.propagate = True
    if settings.oidc_issuer is None:
        raise ServiceConfigurationError("KNOWLEDGE_SERVICE_OIDC_ISSUER is required")
    if settings.model_api_key is None:
        raise ServiceConfigurationError("KNOWLEDGE_SERVICE_MODEL_API_KEY is required")
    runtime = create_database_runtime(settings)
    identity_http = httpx.AsyncClient(trust_env=False)
    openai = AsyncOpenAI(api_key=settings.model_api_key.get_secret_value())
    answer_settings = AnswerSettings()
    embedding_settings = OpenAIEmbeddingSettings()
    answer_model = OpenAIAnswerModel(openai, answer_settings)

    streamer = AnswerStreamer(
        VectorEvidenceSource(
            runtime,
            OpenAIEmbeddingModel(openai, embedding_settings),
            embed_timeout_seconds=embedding_settings.embedding_timeout_seconds,
        ),
        answer_model,
        PolicyFinisher(
            ModelSupportJudge(answer_model),
            ANSWER_POLICY,
            timeout_seconds=answer_settings.timeout_seconds,
        ),
        ANSWER_POLICY,
        answer_settings.budget,
        citations=CurrentCitations(runtime),
        audit=DatabaseAuditTrail(runtime),
        timeout_seconds=answer_settings.timeout_seconds,
    )
    authenticator = Authenticator(
        OidcVerifier(settings.oidc_issuer, settings.oidc_audience, identity_http),
        ContextPolicy(trusted_clients=settings.oidc_trusted_clients),
    )
    app = create_app(
        readiness_check=lambda: database_ready(runtime),
        streamer=streamer,
        authenticator=authenticator,
        conversations=DatabaseConversationStore(runtime),
        job_reports=DatabaseJobReports(runtime),
        job_decisions=DatabaseJobDecisions(runtime),
        sources=DatabaseSourceAdministration(runtime),
        synchronizations=DatabaseSynchronizations(runtime),
        compatible_model=settings.compatible_model(),
    )

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            await openai.close()
            await identity_http.aclose()
            await runtime.dispose()

    app.router.lifespan_context = lifespan
    return app


async def database_ready(runtime: DatabaseRuntime) -> bool:
    """Whether PostgreSQL answers a trivial query within two seconds."""
    try:
        async with asyncio.timeout(READINESS_TIMEOUT_SECONDS):
            async with runtime.transaction() as connection:
                await connection.execute(sa.text("SELECT 1"))
    except Exception as error:
        logger.warning("database not ready: %s", type(error).__name__)
        return False
    return True
```

Check: `uv run python -c "from knowledge_service.service import create_service"` prints nothing and exits 0.

## Step 3 — Unit tests for the composition root

**Coding step.**

**In plain words:** These tests start the service against addresses where nothing listens. They prove it refuses a half configuration, that the real token checker is wired in (a missing token is 401, not 503), that a token is checked against the configured Keycloak, that readiness reports a dead database, and that uvicorn's log lines go through telemetry.

| Test | What it proves |
|---|---|
| `test_the_service_refuses_to_start_without_an_issuer` / `..._model_key` | No half-configured API |
| `test_a_request_without_a_token_is_refused_not_unavailable` | The authenticator is wired: `create_app()` alone would say 503 |
| `test_a_token_is_checked_against_the_configured_issuer` | The verifier must fetch the issuer's keys; with the issuer down the answer is 503, never a guessed caller |
| `test_readiness_reports_a_database_that_does_not_answer` | `/health/ready` is honest |
| `test_the_servers_own_log_lines_go_through_telemetry` | uvicorn's loggers lose their own handlers and propagate |
| `test_a_server_logger_silenced_on_purpose_stays_silent` | `--no-access-log` stays in force: a logger with no handlers and no propagation is left alone |

uvicorn's `--no-access-log` silences the access logger by removing its handlers and its propagation. Re-routing that logger would switch the access log back on, because uvicorn writes access lines whenever the logger has any handler, its parents' included. So `create_service` skips a logger silenced that way.

The fixture `restore_logging` puts the process-wide logging back after each test, because `create_service` changes it.

Create `tests/test_service.py`:

```python
"""The composition root: it refuses half a configuration and wires real parts."""

import base64
import json
import logging
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from knowledge_service.service import (
    SERVER_LOGGERS,
    ServiceConfigurationError,
    create_service,
)
from knowledge_service.settings import Settings
from knowledge_service.telemetry import TelemetryHandler, remove_telemetry

# Port 1 on the loopback: nothing listens, so every connection fails at once.
UNREACHABLE_DATABASE = "postgresql+psycopg://nobody:nothing@127.0.0.1:1/none"
UNREACHABLE_ISSUER = "http://127.0.0.1:1/realms/none"


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    """`create_service` changes process-wide logging; put it back."""
    saved = {
        name: (logging.getLogger(name).handlers[:], logging.getLogger(name).propagate)
        for name in SERVER_LOGGERS
    }
    yield
    for handler in list(logging.getLogger().handlers):
        if isinstance(handler, TelemetryHandler):
            remove_telemetry(handler)
    for name, (handlers, propagate) in saved.items():
        logging.getLogger(name).handlers[:] = handlers
        logging.getLogger(name).propagate = propagate


def settings(**changes: Any) -> Settings:
    values: dict[str, Any] = {
        "database_url": SecretStr(UNREACHABLE_DATABASE),
        "model_api_key": SecretStr("not-a-real-key"),
        "oidc_issuer": UNREACHABLE_ISSUER,
        "database_connect_timeout_seconds": 1,
    }
    values.update(changes)
    return Settings(**values)


def unsigned_token() -> str:
    """A token that asks for RS256 and a key, so the verifier must fetch keys."""

    def part(value: dict[str, object]) -> str:
        raw = json.dumps(value).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return ".".join(
        [part({"alg": "RS256", "kid": "any", "typ": "JWT"}), part({}), "c2ln"]
    )


async def get(app: FastAPI, path: str, **headers: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(path, headers=headers)


def test_the_service_refuses_to_start_without_an_issuer() -> None:
    with pytest.raises(ServiceConfigurationError, match="OIDC_ISSUER"):
        create_service(settings(oidc_issuer=None))


def test_the_service_refuses_to_start_without_a_model_key() -> None:
    with pytest.raises(ServiceConfigurationError, match="MODEL_API_KEY"):
        create_service(settings(model_api_key=None))


async def test_a_request_without_a_token_is_refused_not_unavailable() -> None:
    # `create_app()` alone answers 503: no authenticator. 401 means the
    # service wired one.
    response = await get(create_service(settings()), "/openai/v1/models")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_a_token_is_checked_against_the_configured_issuer() -> None:
    # The verifier has to fetch the issuer's keys; the issuer is down, so
    # the answer is "try again later", never a caller made up without them.
    response = await get(
        create_service(settings()),
        "/openai/v1/models",
        Authorization=f"Bearer {unsigned_token()}",
    )

    assert response.status_code == 503
    assert "data" not in response.json()


async def test_readiness_reports_a_database_that_does_not_answer() -> None:
    response = await get(create_service(settings()), "/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


def test_the_servers_own_log_lines_go_through_telemetry() -> None:
    access = logging.getLogger("uvicorn.access")
    access.addHandler(logging.StreamHandler())
    access.propagate = False

    create_service(settings())

    assert access.handlers == []
    assert access.propagate
    assert any(isinstance(h, TelemetryHandler) for h in logging.getLogger().handlers)


def test_a_server_logger_silenced_on_purpose_stays_silent() -> None:
    # `uvicorn --no-access-log` leaves the access logger with no handlers
    # and no propagation; re-routing it would turn the access log back on.
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False

    create_service(settings())

    assert not access.hasHandlers()
```

Check: `uv run pytest tests/test_service.py -q` gives `7 passed`.

## Step 4 — Keycloak's back channel

**Coding step** (a configuration file).

**In plain words:** One line lets Open WebUI's container reach Keycloak by its Docker name, while browsers and tokens keep `localhost:8180` (Block 3). And the realm's one client moves its browser addresses to port 3300, where Open WebUI will listen (Block 9).

In `deploy/keycloak/compose.yaml`, under `KC_HOSTNAME`, add:

```yaml
      # Server-to-server endpoints (token, keys, user info) answer on the
      # address the caller used, so Open WebUI's container can reach them
      # as http://keycloak:8080 while browsers and the issuer keep
      # http://localhost:8180 (M09-T08).
      KC_HOSTNAME_BACKCHANNEL_DYNAMIC: "true"
```

In `deploy/keycloak/knowledge-service-realm.json`, in the `open-webui` client, change port 3000 to 3300 in three places: `redirectUris` becomes `http://localhost:3300/oauth/oidc/callback`, `webOrigins` becomes `http://localhost:3300`, and the attribute `post.logout.redirect.uris` becomes `http://localhost:3300/`. Change the same port in `tests/keycloak_flow.py` (`REDIRECT_URI`) and `tests/test_keycloak_config.py`. In `tests/test_keycloak_integration.py`, the refused redirect URIs use port 3300, and the `other-port` case becomes `http://localhost:3000/oauth/oidc/callback`.

Keycloak imports the realm only into an empty volume, so the realm change needs a fresh one. This also generates new demo passwords and a new client secret in `deploy/keycloak/.env`:

```text
make keycloak-reset
make keycloak-up
```

Check, from inside Keycloak's network:

```text
docker run --rm --network knowledge-service-keycloak_default curlimages/curl:8.11.1 -s \
  http://keycloak:8080/realms/knowledge-service/.well-known/openid-configuration \
  | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['issuer']); print(d['token_endpoint'])"
```

Expected:

```text
http://localhost:8180/realms/knowledge-service
http://keycloak:8080/realms/knowledge-service/protocol/openid-connect/token
```

Also run `uv run pytest -m integration tests/test_keycloak_integration.py -q`: it should still pass, because the issuer did not change.

## Step 5 — The demo corpus and its seed script

**Coding step.**

**In plain words:** A new environment needs something to answer from. This step adds two short documents, one public and one for engineering only, and a script that loads them into a database and embeds them (Block 8). Running it twice is safe.

| File | What it holds |
|---|---|
| `deploy/open-webui/demo-corpus/public/vpn-access (all staff).md` | Public; its title has parentheses, which tests the M09-T07 rendering in Open WebUI |
| `deploy/open-webui/demo-corpus/engineering/release-freeze.md` | Readable only by `/engineering` |
| `deploy/open-webui/principal-directory.json` | Maps the Source group `engineering` to Keycloak's `/engineering` under the local issuer |
| `scripts/seed_demo_corpus.py` | Registers both Sources once, synchronizes them, creates the embedding space once, and embeds what has no vector |

The script decides about the embedding space before it writes anything. It refuses a database whose current embedding model is another one, and one where this model's space exists but is not current. Either way the search would never read the new vectors. If the checkout moved, a second run updates each Source's folder path. If two runs start at once, one may stop with "another run is synchronizing ...; run this again" instead of a traceback. It returns a report, one line per folder and per Document, which the tests compare.

Create `deploy/open-webui/demo-corpus/public/vpn-access (all staff).md`:

```markdown
# VPN access (all staff)

Every employee connects to the office network through the company VPN.
Install the VPN client from the self-service portal, then sign in with
your work account.

The VPN disconnects after 12 hours. Reconnect to keep working; your
files are not affected.

If the client shows error 4031, your device certificate has expired.
Open the self-service portal and choose "Renew device certificate".
```

Create `deploy/open-webui/demo-corpus/engineering/release-freeze.md`:

```markdown
# Release freeze

The weekly release freeze starts every Thursday at 16:00 Kyiv time and
ends on Monday at 10:00. During the freeze only fixes for incidents of
severity 1 or 2 may be deployed.

To deploy during the freeze, the on-call engineer opens a change request
in the `#release-freeze` channel and names the incident ID.
```

Create `deploy/open-webui/principal-directory.json`:

```json
{
  "issuer": "http://localhost:8180/realms/knowledge-service",
  "users": {},
  "groups": {"engineering": "/engineering"}
}
```

Create `scripts/seed_demo_corpus.py`:

```python
"""Load the Open WebUI demo corpus into a local database and embed it.

    make demo-db

Two local Sources come from `deploy/open-webui/demo-corpus/`: `public/`,
readable by everyone, and `engineering/`, readable by the `/engineering`
group of the local Keycloak. Every available Document is then embedded
with the OpenAI model the service searches with, so a Question finds it.

It reads `KNOWLEDGE_SERVICE_DATABASE_URL` and
`KNOWLEDGE_SERVICE_MODEL_API_KEY`, and can run again: the Sources and the
Embedding Space are created once, unchanged Documents are skipped, and
only Chunks without a vector are sent to the model.
"""

import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import sqlalchemy as sa
from openai import AsyncOpenAI
from sqlalchemy.dialects.postgresql import insert

from knowledge_service.database import DatabaseRuntime, create_database_runtime
from knowledge_service.embeddings.openai_adapter import (
    OpenAIEmbeddingModel,
    OpenAIEmbeddingSettings,
)
from knowledge_service.embeddings.port import EmbeddingModel
from knowledge_service.embeddings.publication import (
    EmbeddingPublicationStatus,
    publish_document_embeddings,
)
from knowledge_service.identifiers import EmbeddingSpaceId, SourceId
from knowledge_service.ingestion.directory_source import DirectorySource
from knowledge_service.ingestion.sources import (
    SourceAccess,
    SynchronizationSuperseded,
)
from knowledge_service.ingestion.synchronization import synchronize_source
from knowledge_service.persistence.documents import load_available_documents
from knowledge_service.persistence.embeddings import (
    insert_embedding_space,
    load_current_embedding_space_id,
    load_embedding_space_id,
)
from knowledge_service.persistence.schema import embedding_spaces, sources
from knowledge_service.settings import Settings
from knowledge_service.worker.handlers import load_principal_directory

DEMO = Path(__file__).resolve().parents[1] / "deploy/open-webui"
# Fixed IDs, so a second run finds the Sources the first one made.
FOLDERS = {
    "public": (
        SourceId(UUID("6d0a6f1e-8b1c-4c55-9d1a-0b5e3c7a1001")),
        SourceAccess(public=True),
    ),
    "engineering": (
        SourceId(UUID("6d0a6f1e-8b1c-4c55-9d1a-0b5e3c7a1002")),
        SourceAccess(public=False, principals=("group:engineering",)),
    ),
}
EMBEDDING_CONCURRENCY = 2
EMBEDDING_TIMEOUT_SECONDS = 60.0


class SeedRefused(Exception):
    """The database cannot hold the demo corpus as it is."""


async def seed(
    runtime: DatabaseRuntime, model: EmbeddingModel, demo: Path = DEMO
) -> list[str]:
    """Register, synchronize, and embed the demo corpus; one line per step."""
    now = datetime.now(UTC)
    report: list[str] = []
    async with runtime.transaction() as connection:
        # One writer at a time decides whether a current space exists.
        await connection.execute(
            sa.text("LOCK TABLE embedding_spaces IN SHARE ROW EXCLUSIVE MODE")
        )
        # Decided before any write: the search reads only the current space,
        # so vectors of any other space would never be found.
        current = await load_current_embedding_space_id(connection, model.identity)
        if current is None:
            if await connection.scalar(
                sa.select(sa.exists().where(embedding_spaces.c.is_current))
            ):
                raise SeedRefused("another embedding model is current")
            if await load_embedding_space_id(connection, model.identity) is not None:
                raise SeedRefused("this model's embedding space is not current")
            await insert_embedding_space(
                connection,
                space_id=EmbeddingSpaceId(uuid4()),
                identity=model.identity,
                is_current=True,
                created_at=now,
            )
        for folder, (source_id, _) in FOLDERS.items():
            await connection.execute(
                insert(sources)
                .values(
                    source_id=source_id.value,
                    kind="local_directory",
                    location=str(demo / "demo-corpus" / folder),
                    display_name=f"Demo corpus: {folder}",
                    enabled=True,
                    created_at=now,
                    updated_at=now,
                )
                # The checkout may have moved since the first run.
                .on_conflict_do_update(
                    index_elements=["source_id"],
                    set_={"location": str(demo / "demo-corpus" / folder)},
                )
            )
    directory = load_principal_directory(demo / "principal-directory.json")
    for folder, (source_id, access) in FOLDERS.items():
        try:
            summary = await synchronize_source(
                runtime,
                DirectorySource(demo / "demo-corpus" / folder, access=access),
                source_id=source_id,
                observed_at=now,
                principal_directory=directory,
            )
        except SynchronizationSuperseded:
            raise SeedRefused(
                f"another run is synchronizing {folder}/; run this again"
            ) from None
        if summary.quarantined or summary.unresolved:
            raise SeedRefused(f"{folder}/ could not be ingested completely")
        changes = sorted(f"{n} {change}" for change, n in summary.changes.items())
        report.append(f"{folder}: {', '.join(changes)}")
    async with runtime.transaction() as connection:
        documents = [
            document
            for source_id, _ in FOLDERS.values()
            for document in await load_available_documents(
                connection, source_id=source_id
            )
        ]
    for document in documents:
        publication = await publish_document_embeddings(
            runtime,
            model,
            document_id=document.document_id,
            concurrency=EMBEDDING_CONCURRENCY,
            request_id=uuid4(),
            timeout_seconds=EMBEDDING_TIMEOUT_SECONDS,
            now=datetime.now(UTC),
        )
        if publication.status not in (
            EmbeddingPublicationStatus.PUBLISHED,
            EmbeddingPublicationStatus.UNCHANGED,
        ):
            raise SeedRefused(f"{document.provenance.external_id} was not embedded")
        report.append(f"{document.provenance.external_id}: {publication.status}")
    return report


async def main() -> int:
    settings = Settings()
    if settings.model_api_key is None:
        sys.stderr.write("KNOWLEDGE_SERVICE_MODEL_API_KEY is required\n")
        return 1
    runtime = create_database_runtime(settings)
    try:
        async with AsyncOpenAI(
            api_key=settings.model_api_key.get_secret_value()
        ) as client:
            model = OpenAIEmbeddingModel(client, OpenAIEmbeddingSettings())
            report = await seed(runtime, model)
    except SeedRefused as refused:
        sys.stderr.write(f"demo corpus not loaded: {refused}\n")
        return 1
    finally:
        await runtime.dispose()
    sys.stdout.write("".join(f"{line}\n" for line in report))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
```

Check: `uv run ruff check scripts/seed_demo_corpus.py` passes. You run it for real in Step 10.

## Step 6 — Open WebUI's secret and Compose file

**Coding step.**

**In plain words:** This step describes the Open WebUI container: which exact image to run, which port to show on your Mac, how users sign in, where chats go, and what to switch off. A small script creates the one secret it needs, once.

The secret script mirrors `scripts/keycloak_env.py`. It writes `WEBUI_SECRET_KEY` to the Git-ignored `deploy/open-webui/.env`, readable only by you. It keeps an existing file, because a new key would sign everyone out and make the stored Keycloak tokens unreadable. It refuses a file whose secret is empty, since Compose would refuse it too and send you back here. A kept file is made owner-only again. Anything else in the way, such as a broken link, gets a plain message instead of a traceback.

Create `scripts/open_webui_env.py`:

```python
"""Create the local Open WebUI's secret once, in a file Git ignores.

`make open-webui-up` runs this before starting Open WebUI. It writes
`deploy/open-webui/.env` with a random `WEBUI_SECRET_KEY`, readable by the
owner only, and prints the file's name but never the value. The key signs
Open WebUI's sessions and encrypts the Keycloak tokens it stores, so an
existing file is kept: a new key would sign everyone out and make the
stored tokens unreadable. `make open-webui-reset` starts over.
"""

import os
import secrets
import sys
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "deploy/open-webui/.env"
NAME = "WEBUI_SECRET_KEY"


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else DEFAULT_PATH
    if path.exists():
        lines = path.read_text(encoding="utf-8").splitlines()
        values = [
            line.split("=", 1)[1] for line in lines if line.startswith(f"{NAME}=")
        ]
        if not values or not values[0].strip():
            sys.stderr.write(
                f"{path.name} lacks {NAME}; run `make open-webui-reset` to start over\n"
            )
            return 1
        # A copy or an editor may have left it readable by others.
        path.chmod(0o600)
        sys.stdout.write(f"kept the existing {path.name}\n")
        return 0
    try:
        # O_EXCL: never replace or follow a file that is already there,
        # such as one another run created meanwhile, or a broken symlink.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        sys.stderr.write(f"{path.name} is in the way; remove it, then run this again\n")
        return 1
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write("# Local Open WebUI secret; generated, never commit.\n")
        file.write(f"{NAME}={secrets.token_urlsafe(32)}\n")
    sys.stdout.write(f"created {path.name} with 1 secret\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
```

The Compose file, setting by setting:

| Group | Settings | Why |
|---|---|---|
| Image | `v0.13.5@sha256:e0dc5a8b...` | The same bytes on every machine |
| Address | `WEBUI_URL`, `CORS_ALLOW_ORIGIN`, port `127.0.0.1:3300` | The realm's one redirect URI; reachable from this Mac only |
| Config wins | `ENABLE_PERSISTENT_CONFIG: "false"` | Otherwise settings saved in the admin screens would override this file after a restart |
| Sign-in | `ENABLE_OAUTH_SIGNUP`, the `OAUTH_*` and `OPENID_*` values; login form, password login, and sign-up off | Keycloak is the only way in; PKCE S256 like the realm demands |
| Connection | Ollama off; one base URL; empty key; `system_oauth` | Block 2 |
| Background calls | six `ENABLE_*_GENERATION: "false"`; web search off | Block 6 |
| Private chats | admin chat access, admin export, sharing, community sharing off | Block 7 |
| Downloads | `OFFLINE_MODE: "true"` | Otherwise Open WebUI downloads an embedding model for its own document search, which we do not use |
| Networks | `default` + external `knowledge-service-keycloak_default`; `host.docker.internal:host-gateway` | Block 3 |
| Health | `curl -fsS http://127.0.0.1:8080/health` | `docker compose up --wait` returns only when it is ready |

Create `deploy/open-webui/compose.yaml`:

```yaml
# Local, non-production Open WebUI for the knowledge service (M09-T08).
#
# Start it with `make open-webui-up` after `make keycloak-up` and the API
# (`make api`). Open WebUI is only a client: users sign in through
# Keycloak, and every chat goes to the API's OpenAI-compatible adapter
# with that user's own access token. Nothing here holds a credential:
# the client secret comes from deploy/keycloak/.env and the session key
# from deploy/open-webui/.env, both generated and ignored by Git.
name: knowledge-service-open-webui

services:
  open-webui:
    # Open WebUI v0.13.5, pinned by digest so every machine runs the same image.
    image: ghcr.io/open-webui/open-webui:v0.13.5@sha256:e0dc5a8bf5c71cadf339d1e7b9408b357da75fb2854f82cad57a1609fadf2a22
    environment:
      # The address browsers use; OAuth redirects are built from it.
      WEBUI_URL: http://localhost:3300
      # Signs Open WebUI's sessions and encrypts the Keycloak tokens it keeps.
      WEBUI_SECRET_KEY: ${WEBUI_SECRET_KEY:?run make open-webui-up}
      # Only pages from this address may call Open WebUI from a browser.
      CORS_ALLOW_ORIGIN: http://localhost:3300
      # No downloads at start: Open WebUI's own document search and its
      # embedding model stay unused, because the API is the knowledge base.
      OFFLINE_MODE: "true"
      # This file is the configuration: values saved in the admin screens
      # never override it after a restart.
      ENABLE_PERSISTENT_CONFIG: "false"

      # Sign-in through Keycloak only: no local passwords, no sign-up form.
      ENABLE_LOGIN_FORM: "false"
      ENABLE_PASSWORD_AUTH: "false"
      ENABLE_SIGNUP: "false"
      ENABLE_OAUTH_SIGNUP: "true"
      # Every Keycloak user may chat; the API decides what they may read.
      DEFAULT_USER_ROLE: user
      OAUTH_PROVIDER_NAME: Keycloak
      OAUTH_CLIENT_ID: open-webui
      OAUTH_CLIENT_SECRET: ${KS_OPEN_WEBUI_CLIENT_SECRET:?run make keycloak-up}
      # Read over Keycloak's network; the document sends browsers to
      # localhost:8180 and Open WebUI's own calls to keycloak:8080.
      OPENID_PROVIDER_URL: http://keycloak:8080/realms/knowledge-service/.well-known/openid-configuration
      OPENID_REDIRECT_URI: http://localhost:3300/oauth/oidc/callback
      OAUTH_SCOPES: openid email profile
      OAUTH_CODE_CHALLENGE_METHOD: S256

      # One connection: the API's OpenAI-compatible adapter on the host.
      ENABLE_OLLAMA_API: "false"
      ENABLE_OPENAI_API: "true"
      OPENAI_API_BASE_URLS: http://host.docker.internal:8000/openai/v1
      OPENAI_API_KEYS: ""
      # system_oauth: send the signed-in user's Keycloak access token as
      # the bearer token, refreshed by Open WebUI before it expires.
      OPENAI_API_CONFIGS: '{"0": {"enable": true, "auth_type": "system_oauth"}}'

      # No background calls to the model: each would be a paid Question
      # the user never asked, and the adapter refuses their parameters.
      ENABLE_TITLE_GENERATION: "false"
      ENABLE_TAGS_GENERATION: "false"
      ENABLE_FOLLOW_UP_GENERATION: "false"
      ENABLE_AUTOCOMPLETE_GENERATION: "false"
      ENABLE_SEARCH_QUERY_GENERATION: "false"
      ENABLE_RETRIEVAL_QUERY_GENERATION: "false"
      ENABLE_WEB_SEARCH: "false"

      # Chats hold Answers, and an Answer holds Document text. Nobody else
      # may read a user's chats: not Open WebUI's admin, whose own grants
      # may not allow that text, and not through a share or an export.
      ENABLE_ADMIN_CHAT_ACCESS: "false"
      ENABLE_ADMIN_EXPORT: "false"
      USER_PERMISSIONS_CHAT_SHARE: "false"
      USER_PERMISSIONS_CHAT_EXPORT: "false"
      ENABLE_COMMUNITY_SHARING: "false"
    ports:
      - "127.0.0.1:3300:8080"
    extra_hosts:
      # The API runs on the host, not in Compose.
      - "host.docker.internal:host-gateway"
    networks:
      - default
      - keycloak
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1:8080/health"]
      interval: 5s
      timeout: 5s
      retries: 60
    volumes:
      # Users, chats, and Open WebUI's own settings.
      - open-webui-data:/app/backend/data

networks:
  keycloak:
    # Made by `make keycloak-up`; Keycloak answers there as `keycloak`.
    name: knowledge-service-keycloak_default
    external: true

volumes:
  open-webui-data:
```

Check: `uv run python scripts/open_webui_env.py /tmp/owui-test.env` prints `created owui-test.env with 1 secret`; running it again prints `kept the existing owui-test.env`. Delete that test file afterwards.

## Step 7 — Makefile targets

**Coding step.**

**In plain words:** Five commands start and stop the pieces in the right way: create the demo database and fill it, serve the API, and start, stop, or remove Open WebUI.

| Target | What it does |
|---|---|
| `demo-db` | Creates `knowledge_service_demo` if it is missing, migrates it, runs the seed script |
| `api` | Serves `create_service` with uvicorn on `127.0.0.1:8000`, against the demo database and the local issuer |
| `open-webui-up` | Creates the secret once, then `docker compose up -d --wait` with both `.env` files |
| `open-webui-down` | Stops it, keeping users and chats |
| `open-webui-reset` | Removes the container, its volume, and the secret |

The demo database is never the test database: the integration tests empty that one. `DEMO_URL` is a piece of shell both recipes start with. It builds the URL like `make test-integration` does, then swaps the database name. If the container is missing, it stops the recipe instead of passing an empty URL on. The password is read at run time and never stored. `DEMO_DATABASE_URL` can replace it; an exported `KNOWLEDGE_SERVICE_DATABASE_URL` cannot, so a shell set up for the tests never points the demo at the test database. `api` runs uvicorn from `.venv` directly, like `worker`, so Ctrl+C stops it gracefully, and without its access log: telemetry would redact each access line to an empty `[redacted]`.

In the `.PHONY` line, after `worker-relay`, add `demo-db api open-webui-up open-webui-down open-webui-reset`. Then add this block above "Combined checks and git hooks" (recipe lines start with a tab):

```make
# ---------------------------------------------------------------------------
# Local product: the API, its demo corpus, and Open WebUI (M09-T08)
# ---------------------------------------------------------------------------

# The API and the demo corpus use their own database in the local container,
# never the test database, which the integration tests empty. The URL is the
# test URL with the database name swapped, built at run time so the password
# stays out of files, and the recipe stops when it cannot be built.
# DEMO_DATABASE_URL replaces it; an exported KNOWLEDGE_SERVICE_DATABASE_URL
# does not, so a shell set up for other work never points the demo elsewhere.
DEMO_DB ?= knowledge_service_demo
LOCAL_ISSUER ?= http://localhost:8180/realms/knowledge-service
DEMO_URL = url="$${DEMO_DATABASE_URL:-}"; \
	if [ -z "$$url" ]; then \
		url="$$(uv run python scripts/test_database_url.py $(TEST_DB_CONTAINER))" || exit 1; \
		url="$${url%/*}/$(DEMO_DB)"; \
	fi
OPEN_WEBUI_COMPOSE = docker compose -f deploy/open-webui/compose.yaml --env-file deploy/keycloak/.env --env-file deploy/open-webui/.env
OPEN_WEBUI_PROJECT = knowledge-service-open-webui

demo-db: ## Create and migrate the demo database, then load and embed the demo corpus
	@if [ -z "$$DEMO_DATABASE_URL" ]; then \
		docker exec $(TEST_DB_CONTAINER) sh -c 'psql -U "$$POSTGRES_USER" -d postgres -Atc "SELECT datname FROM pg_database" | grep -qx $(DEMO_DB) || createdb -U "$$POSTGRES_USER" $(DEMO_DB)' || exit 1; \
	fi
	@$(DEMO_URL); \
	KNOWLEDGE_SERVICE_DATABASE_URL="$$url" uv run alembic upgrade head && \
	KNOWLEDGE_SERVICE_DATABASE_URL="$$url" uv run python scripts/seed_demo_corpus.py

# From .venv directly, like the worker, so Ctrl+C stops uvicorn gracefully.
# No access log: telemetry would redact each line to nothing (M07-T12).
api: ## Serve the API on 127.0.0.1:8000 against the demo database
	@uv sync --locked --quiet
	@$(DEMO_URL); \
	KNOWLEDGE_SERVICE_DATABASE_URL="$$url" \
	KNOWLEDGE_SERVICE_OIDC_ISSUER="$${KNOWLEDGE_SERVICE_OIDC_ISSUER:-$(LOCAL_ISSUER)}" \
		.venv/bin/uvicorn --factory knowledge_service.service:create_service \
		--host 127.0.0.1 --port 8000 --no-access-log

open-webui-up: ## Start the local Open WebUI on http://localhost:3300 (needs keycloak-up)
	uv run python scripts/open_webui_env.py
	$(OPEN_WEBUI_COMPOSE) up -d --wait

open-webui-down: ## Stop the local Open WebUI and keep its users and chats
	docker compose -p $(OPEN_WEBUI_PROJECT) down

# By project name, so it works even when .env is missing.
open-webui-reset: ## Remove the local Open WebUI, its volume, and its secret
	docker compose -p $(OPEN_WEBUI_PROJECT) down -v
	rm -f deploy/open-webui/.env
```

Check: `make -n api` prints the uvicorn command with `--no-access-log`, and `make -n demo-db` prints the `createdb` check. Neither runs anything.

## Step 8 — Configuration tests for Open WebUI

**Coding step.**

**In plain words:** These tests read the Compose file, the realm, and the Keycloak Compose file as text, and fail when they stop agreeing. Examples: a port that no longer matches the redirect URI, a shared key instead of the user's token, a background call switched back on, admin chat access turned on, or a secret written into the file. Two tests list *everything* the service may contain, so a new setting or key fails until someone reviews it and adds it to the list.

| Group | Tests |
|---|---|
| Image and network | pinned by version and digest; exactly one port, on `127.0.0.1` and the realm's port; only the listed service keys (no `network_mode`, no `env_file`); Keycloak's network by its Compose name; the back-channel setting |
| Sign-in | the realm's client with S256; no local login; secrets only as `${NAME:?...}`; the file wins over saved settings |
| The connection | one base URL ending in `COMPATIBLE_PREFIX`; `system_oauth`; exactly the listed settings; every background task off; nobody else reads a user's chats; offline; no web search |
| Demo corpus | the principal directory names the local issuer and only realm groups |
| The secret script | random, owner-only, never printed; kept; a file without it, or with an empty one, refused; a kept file made owner-only; a broken link refused plainly |

Create `tests/test_open_webui_config.py`:

```python
"""The local Open WebUI: pinned, signed in through Keycloak, a client only.

These tests read the files as text, like the Keycloak configuration tests,
so a value that drifts from the realm or the API fails here before anyone
starts a container.
"""

import json
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from knowledge_service.app import COMPATIBLE_PREFIX

ROOT = Path(__file__).resolve().parents[1]
OPEN_WEBUI = ROOT / "deploy/open-webui"
KEYCLOAK = ROOT / "deploy/keycloak"
SCRIPT = ROOT / "scripts/open_webui_env.py"
SETTING = re.compile(r"^      ([A-Z0-9_]+): (.+)$", re.MULTILINE)
REQUIRED = re.compile(r"^\$\{([A-Z0-9_]+):\?[^}]+\}$")
# Every background call Open WebUI can make to a model on its own.
TASKS = (
    "ENABLE_TITLE_GENERATION",
    "ENABLE_TAGS_GENERATION",
    "ENABLE_FOLLOW_UP_GENERATION",
    "ENABLE_AUTOCOMPLETE_GENERATION",
    "ENABLE_SEARCH_QUERY_GENERATION",
    "ENABLE_RETRIEVAL_QUERY_GENERATION",
)

PRIVATE_CHATS = (
    "ENABLE_ADMIN_CHAT_ACCESS",
    "ENABLE_ADMIN_EXPORT",
    "USER_PERMISSIONS_CHAT_SHARE",
    "USER_PERMISSIONS_CHAT_EXPORT",
    "ENABLE_COMMUNITY_SHARING",
)
EXPECTED_SETTINGS = {
    "WEBUI_URL",
    "WEBUI_SECRET_KEY",
    "CORS_ALLOW_ORIGIN",
    "OFFLINE_MODE",
    "ENABLE_PERSISTENT_CONFIG",
    "ENABLE_LOGIN_FORM",
    "ENABLE_PASSWORD_AUTH",
    "ENABLE_SIGNUP",
    "ENABLE_OAUTH_SIGNUP",
    "DEFAULT_USER_ROLE",
    "OAUTH_PROVIDER_NAME",
    "OAUTH_CLIENT_ID",
    "OAUTH_CLIENT_SECRET",
    "OPENID_PROVIDER_URL",
    "OPENID_REDIRECT_URI",
    "OAUTH_SCOPES",
    "OAUTH_CODE_CHALLENGE_METHOD",
    "ENABLE_OLLAMA_API",
    "ENABLE_OPENAI_API",
    "OPENAI_API_BASE_URLS",
    "OPENAI_API_KEYS",
    "OPENAI_API_CONFIGS",
    *TASKS,
    "ENABLE_WEB_SEARCH",
    *PRIVATE_CHATS,
}


def compose() -> str:
    return (OPEN_WEBUI / "compose.yaml").read_text()


def service_block() -> list[str]:
    """The lines of the `open-webui` service, up to the next top-level key."""
    lines = compose().split("services:\n", 1)[1].splitlines()
    end = next(i for i, line in enumerate(lines) if re.match(r"^\S", line))
    return lines[:end]


def block(key: str) -> list[str]:
    """The lines under one key of the service, such as `ports`."""
    lines = service_block()
    start = lines.index(f"    {key}:") + 1
    end = next(
        (
            i
            for i, line in enumerate(lines[start:], start)
            if re.match(r"^ {0,4}\S", line)
        ),
        len(lines),
    )
    return [
        line
        for line in lines[start:end]
        if line.strip() and not line.strip().startswith("#")
    ]


def environment() -> dict[str, str]:
    """The service's environment, quotes around a value removed."""
    found = {name: value.strip() for name, value in SETTING.findall(compose())}
    return {
        name: value[1:-1] if value[:1] in "'\"" and value[-1:] == value[:1] else value
        for name, value in found.items()
    }


def realm() -> dict[str, Any]:
    return json.loads((KEYCLOAK / "knowledge-service-realm.json").read_text())


def realm_client() -> dict[str, Any]:
    (found,) = [c for c in realm()["clients"] if c["clientId"] == "open-webui"]
    return found


def keycloak_issuer() -> str:
    hostname = re.search(r"KC_HOSTNAME: (\S+)", (KEYCLOAK / "compose.yaml").read_text())
    assert hostname is not None
    return f"{hostname[1]}/realms/{realm()['realm']}"


# --- The image and the network --------------------------------------------------------


def test_the_image_is_pinned_by_version_and_digest() -> None:
    pinned = r"ghcr\.io/open-webui/open-webui:v\d+\.\d+\.\d+@sha256:[0-9a-f]{64}"
    assert re.search(rf"^    image: {pinned}$", compose(), re.MULTILINE)


def test_it_listens_on_this_machine_only_at_the_realms_address() -> None:
    (origin,) = realm_client()["webOrigins"]
    (redirect,) = realm_client()["redirectUris"]
    port = origin.rsplit(":", 1)[1]

    # The whole list: an extra `- 3002:8080` would listen on every address.
    assert block("ports") == [f'      - "127.0.0.1:{port}:8080"']
    assert environment()["WEBUI_URL"] == origin
    assert environment()["CORS_ALLOW_ORIGIN"] == origin
    assert environment()["OPENID_REDIRECT_URI"] == redirect


def test_the_service_sets_only_these_keys() -> None:
    # No `network_mode: host`, `env_file`, extra volumes, or anything else
    # these tests do not read.
    keys = [m[1] for line in service_block() if (m := re.match(r"^    (\w+):", line))]

    assert keys == [
        "image",
        "environment",
        "ports",
        "extra_hosts",
        "networks",
        "healthcheck",
        "volumes",
    ]


def test_it_joins_keycloaks_network_by_its_compose_name() -> None:
    project = re.search(r"^name: (\S+)$", (KEYCLOAK / "compose.yaml").read_text(), re.M)
    assert project is not None

    assert f"name: {project[1]}_default\n    external: true" in compose()
    assert environment()["OPENID_PROVIDER_URL"] == (
        f"http://keycloak:8080/realms/{realm()['realm']}"
        "/.well-known/openid-configuration"
    )


def test_keycloak_answers_server_calls_on_the_address_they_used() -> None:
    # Without it the token endpoint would be localhost:8180, which inside
    # Open WebUI's container is Open WebUI itself.
    assert (
        'KC_HOSTNAME_BACKCHANNEL_DYNAMIC: "true"'
        in (KEYCLOAK / "compose.yaml").read_text()
    )


# --- Sign-in --------------------------------------------------------------------------


def test_users_sign_in_only_through_the_realms_client_with_pkce() -> None:
    env = environment()

    assert env["OAUTH_CLIENT_ID"] == realm_client()["clientId"]
    assert realm_client()["attributes"]["pkce.code.challenge.method"] == "S256"
    assert env["OAUTH_CODE_CHALLENGE_METHOD"] == "S256"
    assert env["ENABLE_OAUTH_SIGNUP"] == "true"
    for local_login in ("ENABLE_LOGIN_FORM", "ENABLE_PASSWORD_AUTH", "ENABLE_SIGNUP"):
        assert env[local_login] == "false", local_login


def test_every_secret_comes_from_a_generated_file() -> None:
    env = environment()

    assert REQUIRED.match(env["OAUTH_CLIENT_SECRET"])[1] == (  # type: ignore[index]
        "KS_OPEN_WEBUI_CLIENT_SECRET"
    )
    assert REQUIRED.match(env["WEBUI_SECRET_KEY"])[1] == "WEBUI_SECRET_KEY"  # type: ignore[index]
    # An OpenAI key would be sent instead of the user's token.
    assert env["OPENAI_API_KEYS"] == ""


def test_the_configuration_in_this_file_wins_over_saved_settings() -> None:
    assert environment()["ENABLE_PERSISTENT_CONFIG"] == "false"


# --- The one connection ---------------------------------------------------------------


def test_the_only_model_connection_is_the_compatible_adapter() -> None:
    env = environment()

    assert env["ENABLE_OLLAMA_API"] == "false"
    assert env["OPENAI_API_BASE_URLS"] == (
        f"http://host.docker.internal:8000{COMPATIBLE_PREFIX}"
    )
    assert ";" not in env["OPENAI_API_BASE_URLS"]


def test_each_chat_carries_the_signed_in_users_own_token() -> None:
    configs = json.loads(environment()["OPENAI_API_CONFIGS"])

    assert configs == {"0": {"enable": True, "auth_type": "system_oauth"}}


def test_the_environment_holds_only_these_settings() -> None:
    # Any other setting, such as OLLAMA_BASE_URL, TASK_MODEL_EXTERNAL, or
    # ENABLE_CODE_INTERPRETER, fails here until it is reviewed and listed.
    assert set(environment()) == EXPECTED_SETTINGS


@pytest.mark.parametrize("setting", PRIVATE_CHATS)
def test_nobody_else_reads_a_users_chats(setting: str) -> None:
    # An Answer holds Document text: an admin or a shared link would show it
    # to someone whose grants were never checked.
    assert environment()[setting] == "false"


@pytest.mark.parametrize("task", TASKS)
def test_open_webui_never_asks_the_model_on_its_own(task: str) -> None:
    assert environment()[task] == "false"


def test_open_webui_downloads_nothing_and_searches_no_web() -> None:
    assert environment()["OFFLINE_MODE"] == "true"
    assert environment()["ENABLE_WEB_SEARCH"] == "false"


# --- The demo corpus ------------------------------------------------------------------


def test_demo_groups_are_the_realms_groups_under_its_issuer() -> None:
    directory = json.loads((OPEN_WEBUI / "principal-directory.json").read_text())
    groups = {f"/{group['name']}" for group in realm()["groups"]}

    assert directory["issuer"] == keycloak_issuer()
    assert set(directory["groups"].values()) <= groups
    assert directory["users"] == {}


# --- The generated secret -------------------------------------------------------------


def generate(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), str(path)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_secret_is_random_owner_only_and_never_printed(tmp_path: Path) -> None:
    first, second = tmp_path / "a.env", tmp_path / "b.env"

    created = generate(first)
    generate(second)

    assert created.returncode == 0
    value = first.read_text().split("WEBUI_SECRET_KEY=", 1)[1].strip()
    assert len(value) >= 40
    assert value not in created.stdout + created.stderr
    assert value not in second.read_text()
    assert stat.S_IMODE(first.stat().st_mode) == 0o600


def test_an_existing_secret_is_kept(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    generate(path)
    before = path.read_text()

    kept = generate(path)

    assert kept.returncode == 0
    assert path.read_text() == before


def test_a_file_without_the_secret_is_refused(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("# emptied by hand\n")

    refused = generate(path)

    assert refused.returncode == 1
    assert "open-webui-reset" in refused.stderr


def test_an_empty_secret_is_refused(tmp_path: Path) -> None:
    # Compose would refuse it as missing and send the user back here.
    path = tmp_path / ".env"
    path.write_text("WEBUI_SECRET_KEY=\n")

    assert generate(path).returncode == 1


def test_a_kept_secret_is_made_owner_only(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    generate(path)
    path.chmod(0o644)

    generate(path)

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_broken_link_in_the_way_is_refused_plainly(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.symlink_to(tmp_path / "missing")

    refused = generate(path)

    assert refused.returncode == 1
    assert "Traceback" not in refused.stderr
    assert not (tmp_path / "missing").exists()
```

Check: `uv run pytest tests/test_open_webui_config.py -q` gives `30 passed`. In the prototype, nine changes that slipped past an earlier version (an extra port, a long-syntax port, `network_mode: host`, an `env_file`, admin chat access on or removed, `OLLAMA_BASE_URL`, `TASK_MODEL_EXTERNAL`, `ENABLE_CODE_INTERPRETER`) each failed at least one test.

## Step 9 — Integration tests

**Coding step.**

**In plain words:** Two test files use the real infrastructure without a browser or a paid call. The first signs each demo user in to Keycloak and checks that the real service accepts their token and lists the model, and refuses a changed one. The second runs the seed script against PostgreSQL with a fake embedding model, and checks who may read what and that a second run sends nothing.

| Test | What it proves |
|---|---|
| `test_a_demo_users_token_lists_the_knowledge_base[alice/bob/carol]` | Keycloak's real keys verify real tokens in `create_service` |
| `test_a_changed_token_is_refused` | A token with a flipped signature is 401 `unauthenticated` |
| `test_the_service_is_ready_with_its_database` | Readiness with a real database |
| `test_the_corpus_is_loaded_embedded_and_granted_as_configured` | Every Chunk has a vector; public is public; release-freeze is `/engineering` only |
| `test_a_second_run_changes_nothing_and_sends_nothing` | Safe to run twice; no batch reaches the model |
| `test_a_database_searching_another_model_is_left_alone` | Refused before anything is written |
| `test_a_space_that_is_not_current_is_refused_before_any_write` | This model's space exists but is not current: refused, no Source written |
| `test_a_moved_checkout_updates_the_sources_location` | A second run from another folder updates both paths |
| `test_two_runs_at_once_end_in_a_loaded_corpus_or_a_clear_refusal` | Two runs at once: at most one `SeedRefused`, never another error, and every Chunk embedded |

The seed tests load the script by its path with `importlib`, because `scripts/` is not a package the tests import.

Create `tests/test_service_integration.py`:

```python
"""The running service with the local Keycloak and PostgreSQL.

What Open WebUI does first, without a browser or a paid call: a demo user
logs in through Keycloak, and the service built by `create_service`
verifies that token against Keycloak's real keys and lists the model. The
tests skip themselves without Keycloak or the test database.
"""

import logging
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from keycloak_flow import ISSUER, SECRETS, local_secrets, log_in
from knowledge_service.compatibility.models import DEFAULT_MODEL_ID
from knowledge_service.service import create_service
from knowledge_service.settings import Settings
from knowledge_service.telemetry import TelemetryHandler, remove_telemetry

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    yield
    for handler in list(logging.getLogger().handlers):
        if isinstance(handler, TelemetryHandler):
            remove_telemetry(handler)


@pytest.fixture
async def keycloak() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(timeout=10) as client:
        try:
            found = await client.get(f"{ISSUER}/.well-known/openid-configuration")
        except httpx.TransportError:
            pytest.skip("no local Keycloak: run `make keycloak-up`")
        if not SECRETS.exists():
            pytest.skip("no local Keycloak secrets: run `make keycloak-up`")
        assert found.status_code == 200, "Keycloak answers, but without the realm"
        yield client


@pytest.fixture
async def service(migrated_database: str) -> AsyncIterator[FastAPI]:
    app = create_service(
        Settings(
            database_url=SecretStr(migrated_database),
            model_api_key=SecretStr("not-a-real-key"),
            oidc_issuer=ISSUER,
        )
    )
    async with app.router.lifespan_context(app):
        yield app


async def token_of(keycloak: httpx.AsyncClient, user: str) -> str:
    secrets = local_secrets()
    tokens = await log_in(
        keycloak,
        user,
        secrets[f"KS_{user.upper()}_PASSWORD"],
        client_secret=secrets["KS_OPEN_WEBUI_CLIENT_SECRET"],
    )
    return tokens.access_token


async def get(app: FastAPI, path: str, **headers: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(path, headers=headers)


@pytest.mark.parametrize("user", ["alice", "bob", "carol"])
async def test_a_demo_users_token_lists_the_knowledge_base(
    keycloak: httpx.AsyncClient, service: FastAPI, user: str
) -> None:
    token = await token_of(keycloak, user)

    response = await get(service, "/openai/v1/models", Authorization=f"Bearer {token}")

    assert response.status_code == 200
    assert [model["id"] for model in response.json()["data"]] == [DEFAULT_MODEL_ID]


async def test_a_changed_token_is_refused(
    keycloak: httpx.AsyncClient, service: FastAPI
) -> None:
    token = await token_of(keycloak, "alice")
    header, payload, signature = token.split(".")
    flipped = signature[:-2] + ("AA" if signature[-2:] != "AA" else "BB")

    response = await get(
        service,
        "/openai/v1/models",
        Authorization=f"Bearer {header}.{payload}.{flipped}",
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_the_service_is_ready_with_its_database(service: FastAPI) -> None:
    response = await get(service, "/health/ready")

    assert response.json() == {"status": "ready"}
```

Create `tests/test_demo_corpus_integration.py`:

```python
"""The Open WebUI demo corpus: loaded once, readable only as configured."""

import asyncio
import importlib.util
import shutil
from collections.abc import AsyncIterator, Coroutine
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import uuid4

import pytest
import sqlalchemy as sa
from pydantic import SecretStr

from fakes import FakeEmbeddingModel
from knowledge_service.access import Subject
from knowledge_service.database import DatabaseRuntime, create_database_runtime
from knowledge_service.embeddings.port import EmbeddingLimits, EmbeddingModelIdentity
from knowledge_service.identifiers import EmbeddingSpaceId
from knowledge_service.identity.context import group_id_for
from knowledge_service.persistence.access import load_readers
from knowledge_service.persistence.embeddings import insert_embedding_space
from knowledge_service.persistence.schema import chunk_embeddings, chunks, sources
from knowledge_service.settings import Settings

pytestmark = pytest.mark.integration

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/seed_demo_corpus.py"
ISSUER = "http://localhost:8180/realms/knowledge-service"
# Long enough for a whole demo Document in one Chunk.
LIMITS = EmbeddingLimits(max_inputs=16, max_input_tokens=2_000, max_batch_tokens=8_000)


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_demo_corpus", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
async def runtime(migrated_database: str) -> AsyncIterator[DatabaseRuntime]:
    runtime = create_database_runtime(
        Settings(database_url=SecretStr(migrated_database))
    )
    try:
        yield runtime
    finally:
        await runtime.dispose()


async def count(runtime: DatabaseRuntime, table: sa.Table) -> int:
    async with runtime.transaction() as connection:
        found = await connection.scalar(sa.select(sa.func.count()).select_from(table))
    return int(found or 0)


async def test_the_corpus_is_loaded_embedded_and_granted_as_configured(
    runtime: DatabaseRuntime,
) -> None:
    script = load_script()

    report = await script.seed(runtime, FakeEmbeddingModel(limits=LIMITS))

    assert report == [
        "public: 1 created",
        "engineering: 1 created",
        "vpn-access (all staff).md: published",
        "release-freeze.md: published",
    ]
    assert await count(runtime, chunk_embeddings) == await count(runtime, chunks)
    async with runtime.transaction() as connection:
        public_id, engineering_id = (
            source_id for source_id, _ in script.FOLDERS.values()
        )
        public = await load_readers(
            connection,
            source_id=public_id,
            external_ids=["vpn-access (all staff).md"],
        )
        engineering = await load_readers(
            connection, source_id=engineering_id, external_ids=["release-freeze.md"]
        )
    assert public == {"vpn-access (all staff).md": frozenset({Subject.public()})}
    assert engineering == {
        "release-freeze.md": frozenset(
            {Subject.group(group_id_for(ISSUER, "/engineering"))}
        )
    }


async def test_a_second_run_changes_nothing_and_sends_nothing(
    runtime: DatabaseRuntime,
) -> None:
    script = load_script()
    model = FakeEmbeddingModel(limits=LIMITS)
    await script.seed(runtime, model)
    sent = len(model.batches)

    report = await script.seed(runtime, model)

    assert report == [
        "public: 1 unchanged",
        "engineering: 1 unchanged",
        "vpn-access (all staff).md: unchanged",
        "release-freeze.md: unchanged",
    ]
    assert len(model.batches) == sent


async def test_a_database_searching_another_model_is_left_alone(
    runtime: DatabaseRuntime,
) -> None:
    script = load_script()
    async with runtime.transaction() as connection:
        await insert_embedding_space(
            connection,
            space_id=EmbeddingSpaceId(uuid4()),
            identity=EmbeddingModelIdentity(
                provider="other", model="other-embedding", dimensions=8
            ),
            is_current=True,
            created_at=datetime.now(UTC),
        )

    with pytest.raises(script.SeedRefused, match="another embedding model"):
        await script.seed(runtime, FakeEmbeddingModel(limits=LIMITS))

    assert await count(runtime, sources) == 0


async def test_a_space_that_is_not_current_is_refused_before_any_write(
    runtime: DatabaseRuntime,
) -> None:
    # This model's own space exists, but the search reads another one.
    script = load_script()
    model = FakeEmbeddingModel(limits=LIMITS)
    async with runtime.transaction() as connection:
        await insert_embedding_space(
            connection,
            space_id=EmbeddingSpaceId(uuid4()),
            identity=model.identity,
            is_current=False,
            created_at=datetime.now(UTC),
        )

    with pytest.raises(script.SeedRefused, match="not current"):
        await script.seed(runtime, model)

    assert await count(runtime, sources) == 0


async def test_a_moved_checkout_updates_the_sources_location(
    runtime: DatabaseRuntime, tmp_path: Path
) -> None:
    script = load_script()
    moved = tmp_path / "open-webui"
    shutil.copytree(script.DEMO, moved)
    await script.seed(runtime, FakeEmbeddingModel(limits=LIMITS))

    await script.seed(runtime, FakeEmbeddingModel(limits=LIMITS), moved)

    async with runtime.transaction() as connection:
        locations = set(await connection.scalars(sa.select(sources.c.location)))
    assert locations == {
        str(moved / "demo-corpus" / "public"),
        str(moved / "demo-corpus" / "engineering"),
    }


async def test_two_runs_at_once_end_in_a_loaded_corpus_or_a_clear_refusal(
    runtime: DatabaseRuntime,
) -> None:
    script = load_script()

    runs: list[Coroutine[Any, Any, list[str]]] = [
        script.seed(runtime, FakeEmbeddingModel(limits=LIMITS)) for _ in range(2)
    ]
    outcomes = await asyncio.gather(*runs, return_exceptions=True)

    failures = [o for o in outcomes if isinstance(o, BaseException)]
    assert all(isinstance(f, script.SeedRefused) for f in failures), failures
    assert len(failures) < 2
    assert await count(runtime, chunk_embeddings) == await count(runtime, chunks)
```

Check: with Keycloak running, these two files give `11 passed`. Without Keycloak, the first file's 5 tests are skipped. The last three seed tests were written after the review; each failed on the earlier version of the script.

### Step 9, continued — The sources list as Open WebUI shows it

**Coding step.** This part was found while doing Step 10, item 8, so the lesson's first version lacked it.

**In plain words:** M09-T07 wrote a title's parentheses and square brackets as HTML character references, such as `&#40;`, because a CommonMark parser turns them back into `(`. Open WebUI does not: the source line read `vpn-access &#40;all staff&#41;`. This step writes ordinary brackets instead, in a way that still opens no link and no math.

What Open WebUI v0.13.5 showed, checked by editing an Answer's text in the chat:

| Written | Shown | Why it matters |
|---|---|---|
| `&#40;all staff&#41;`, `&lpar;`, even `&amp;` | exactly as typed | No character reference is ever decoded |
| `\(b\)` or `\[x\]` | a formula | A backslash pair is math, read before Markdown's escapes |
| `\(x)` or `\[x]` (opening escaped, closing bare) | `(x)`, `[x]` | Math needs its closing `\)` or `\]` |
| `\[x]` right before `(http\:\/\/evil.test)` | plain text | An escaped `[` cannot open a link |
| `\\(x\\)`, `\\[x\\]` outside a link | `\(x\)`, `\[x\]` | An escaped backslash does not start math |
| `[a \\[y\\]](<url>)`, inside a link's text | `a` and a formula | Inside a link's text, a bare bracket after a backslash is math |

The rule that follows: escape every ASCII punctuation mark with a backslash, as before, but leave `)` and `]` bare, since math cannot close without `\)` or `\]`, and with every `[` and `(` escaped no link can open. Inside a link's text a bare `]` would end the link early, so there brackets that pair up stay bare, which CommonMark allows, and an unpaired one, or one right after a backslash, stays a character reference. Such a title shows `&#93;` as typed: ugly, but it runs nothing, and it is rare.

In `src/knowledge_service/compatibility/citations.py`, replace the paragraph of the module docstring that starts with `- **Text stays text.**` so it ends with:

```text
  become an automatic link; the reader sees the title exactly. Closing
  parentheses and brackets are the marks left as they are: Open WebUI reads
  `\\(...\\)` and `\\[...\\]` as math before Markdown's escapes, and math needs
  its closing `\\)` or `\\]`. With every opening one escaped, neither closing
  mark can end a link. Inside a link's text, where a bare `]` would end it,
  brackets that pair up stay as they are, and only an unpaired one is
  written as a character reference, such as `&#93;`, which Open WebUI shows
  as typed (M09-T08).
```

Replace the `_REFERENCES` constant and its comment with:

```python
# Left unescaped: `\\)` or `\\]` would close math in Open WebUI.
_UNESCAPED: Final = frozenset(")]")
# An unpaired bracket inside a link's text: a bare one would end or open a
# link there, and a backslash pair would be math.
_REFERENCES: Final = {"[": "&#91;", "]": "&#93;"}
```

Replace `_line` with:

```python
def _line(citation: CitationPayload) -> str:
    named = _label(citation.title, citation.heading_path)
    link = web_link(citation.source_link)
    if link is not None:
        text = _plain(named or link, link_text=True)
        # An angle-bracket destination may hold parentheses; `display_url`
        # already refused `<`, `>`, spaces, and line breaks.
        destination = f"(<{link}>)"
        return f"[{text}]{destination}"
    label = _plain(named)
    location = _single_line(citation.source_link or "")
    if not location:
        return label
    code = _code(location)
    return f"{label} ({code})" if label else code
```

And replace `_plain` with these two functions:

```python
def _plain(value: str, *, link_text: bool = False) -> str:
    """`value` on one line, with every ASCII punctuation mark escaped
    except a closing parenthesis or bracket; in a link's text, brackets
    that pair up are kept and unpaired ones become character references."""
    text = _single_line(value)
    paired = _paired_brackets(text) if link_text else frozenset[int]()
    return "".join(
        character
        if index in paired
        else _REFERENCES[character]
        if link_text and character in _REFERENCES
        else f"\\{character}"
        if character in _PUNCTUATION and character not in _UNESCAPED
        else character
        for index, character in enumerate(text)
    )


def _paired_brackets(text: str) -> frozenset[int]:
    """The positions of square brackets that close what they open.

    A bracket right after a backslash never counts: in a link's text, Open
    WebUI reads `\\[y\\]` as math even when each backslash is escaped.
    """
    opened: list[int] = []
    paired: set[int] = set()
    for index, character in enumerate(text):
        if index and text[index - 1] == "\\":
            continue
        if character == "[":
            opened.append(index)
        elif character == "]" and opened:
            paired.update((opened.pop(), index))
    return frozenset(paired)
```

In `tests/test_compatible_citations.py`, add `import re` at the top, add below `MARKDOWN`:

```python
# A closing parenthesis or bracket after an odd number of backslashes:
# Open WebUI would read it as the end of math.
MATH_CLOSER: Final = re.compile(r"(?<!\\)(?:\\\\)*\\[)\]]")
# A bare bracket right after a backslash shown as text.
BACKSLASH_BRACKET: Final = re.compile(r"\\\\[\[\]]")
```

Replace `test_a_title_is_never_read_as_math` (its parameters stay):

```python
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
    # Open WebUI reads `\\(...\\)` and `\\[...\\]` as math, so no closing
    # parenthesis or bracket may follow an escaping backslash. Nor is a
    # character reference written: Open WebUI shows `&#40;` as typed.
    for link in (None, WIKI):
        section = sources_section(
            [cited(title=title, heading_path="Setup (v2)", source_link=link)],
            Language.ENGLISH,
        )

        assert MATH_CLOSER.search(section) is None
        if link is None:
            assert "&#" not in section
        else:
            # In a link's text Open WebUI reads `\\[y\\]` as math even when
            # each backslash is escaped.
            assert BACKSLASH_BRACKET.search(section) is None
        assert items(section) == [f"{title} — Setup (v2)"]
```

And add, before the test of closed fences:

```python
@pytest.mark.parametrize("title", ["Leave ] policy", "Leave [ policy", "a ] b [ c"])
def test_an_unpaired_bracket_in_a_link_is_a_character_reference(title: str) -> None:
    # A bare one would end or open the link; a backslash pair would be math.
    section = sources_section(
        [cited(title=title, heading_path=None, source_link=WIKI)], Language.ENGLISH
    )

    assert items(section) == [title]
    assert links(section) == [MARKDOWN.normalizeLink(WIKI)]
    assert MATH_CLOSER.search(section) is None
```

Check: `uv run pytest tests/test_compatible_citations.py -q` gives `58 passed`. Taking out the line `if index and text[index - 1] == "\\":` fails exactly the `Formula` case of `test_a_title_is_never_read_as_math`.

## Step 10 — Start everything and chat

**No coding in this step.**

This is the lesson's main check: a new local environment discovers the model and completes a streamed, cited conversation. Do it in this order. Port 3300 must be free (Block 9).

1. `make keycloak-up` (already done in Step 4).
2. `make demo-db`. Expected last lines:

   ```text
   public: 1 created
   engineering: 1 created
   vpn-access (all staff).md: published
   release-freeze.md: published
   ```

   Run it a second time: every line says `unchanged`.
3. In a second terminal, `make api`. Then `curl -s http://127.0.0.1:8000/health/ready` gives `{"status":"ready"}`, and `curl -s http://127.0.0.1:8000/openai/v1/models` gives a 401 in OpenAI's shape.
4. `make open-webui-up`. It returns when the container is healthy, after about 30 seconds the first time.
5. Open `http://localhost:3300`. The only button is "Continue with Keycloak". Sign in as **carol** first: she becomes Open WebUI's admin (Block 5). The passwords are in `deploy/keycloak/.env`.
6. Admin setup, once: Admin Panel, Settings, Models, "Knowledge base". Set Visibility to **Public**. Open **Features** (v0.13.5's name for the Capabilities) and turn every switch off, **Builtin Tools** above all; the switches move as you click, so look before each one. Choose **Save & Update**.
7. Sign out, sign in as **alice**, choose "Knowledge base", and ask "When does the release freeze start?". The text appears, then **Sources** with `release-freeze`. Ask a follow-up, "Which incidents may still be deployed during it?". The answer names severity 1 or 2, with the same source.
8. Ask as alice "What does VPN error 4031 mean?". Check that the source title shows `vpn-access (all staff)` with ordinary parentheses, not typeset as a formula and not as `&#40;all staff&#41;` (the M09-T07 check that was left for this screen; "Step 9, continued" is what makes it pass).
9. Sign in as **bob** and ask about the release freeze: "The documents do not contain enough to answer this." Ask about VPN error 4031: a cited answer.
10. Count the calls: in the `make api` terminal, two chat turns show exactly two `"message": "answer stream started"` lines. There are no title or tag calls.
11. Privacy: as carol, Admin Panel, Users offers no way into alice's chats; the prototype checked the same through Open WebUI's API, which answered 401. As alice, sharing a chat is not offered or fails.

If a chat shows "This parameter is not supported", Builtin Tools are still on (Block 4). If alice sees no model, Visibility is not Public (Block 5). If sign-in fails with an error page, check `docker logs knowledge-service-open-webui-open-webui-1` for the token call: the back channel (Step 4) is missing.

Cost of one Question: one embedding call (about 10 tokens) and two calls to `gpt-5.4-mini` (the Answer, then the support check), about 400 input and 60 to 80 output tokens each. That is well under a cent per Question.

## Step 11 — Documentation

**Coding step** (documentation).

**In plain words:** Write down the start order, the network names, and the admin setup where operators look for them, and update the threat model now that Open WebUI exists.

| File | Change |
|---|---|
| `docs/operations.md` | New section "Local Open WebUI": start order, the network-names table from Block 3, the admin setup from Blocks 4 and 5, private chats from Block 7, the logs, known limits |
| `docs/architecture.md` | One paragraph on `service.create_service` after "Domain values, settings, the database runtime, and the HTTP application stay at the top level." |
| `docs/threat-model.md` | The Open WebUI entry point row; Keycloak's row no longer says "later"; the "no production entry point" sentences now name `create_service`; the back-channel limit is resolved for Open WebUI; a new limit about Open WebUI's own copy of chats |
| `README.md` | The five new `make` targets and a pointer to the operations section |

Add this section at the end of `docs/operations.md`:

```markdown
## Local Open WebUI

Open WebUI (`deploy/open-webui/compose.yaml`, v0.13.5 pinned by digest)
is only a client. Users sign in through Keycloak, and every chat goes to
the API's OpenAI-compatible adapter with that user's own access token, so
the API decides who may read what, as for any other client. Start in this
order:

1. `make keycloak-up`, which also creates the Docker network Open WebUI joins.
2. `make demo-db`: a separate `knowledge_service_demo` database, migrated,
   with the demo corpus in `deploy/open-webui/demo-corpus/` loaded and
   embedded (a fraction of a cent of OpenAI embeddings).
3. `make api`: the API on `127.0.0.1:8000`.
4. `make open-webui-up`, then open `http://localhost:3300` and choose
   "Continue with Keycloak". Port 3300 must be free: it is the realm's one
   redirect URI.

| Caller | Address | Why this name |
|---|---|---|
| Browser to Open WebUI | `http://localhost:3300` | Published on 127.0.0.1 only; the realm's redirect URI and web origin |
| Browser to Keycloak | `http://localhost:8180` | The issuer every token names, and the login page |
| Open WebUI to Keycloak | `http://keycloak:8080` on `knowledge-service-keycloak_default` | Discovery, token, keys, and user info; `KC_HOSTNAME_BACKCHANNEL_DYNAMIC` answers server calls on the address they used, while the issuer stays `localhost:8180` |
| Open WebUI to the API | `http://host.docker.internal:8000/openai/v1` | The API runs on the host |
| API to Keycloak | `http://localhost:8180` | Discovery and signing keys for that issuer |

Admin setup, once per new Open WebUI volume:

1. Sign in first as carol: the first account Open WebUI creates becomes
   its own admin. That role is Open WebUI's, not the service's.
2. Admin Panel, Settings, Models, "Knowledge base": set Visibility to
   Public, or users who are not Open WebUI admins see no model.
3. In the same screen, open "Features" (Open WebUI's name for the model's
   capabilities) and turn every switch off, "Builtin Tools" above all, then
   choose "Save & Update". With Builtin Tools on, a saved chat sends Open WebUI's own
   tools in `tools`, and the adapter refuses the chat with
   `unsupported_parameter`. Open WebUI caches its model list, so a change
   here shows from the next chat after the list is reloaded.

Background model calls (titles, tags, follow-ups, autocomplete, query
generation), Ollama, web search, password login, and downloads are off in
the Compose file. So are the admin's access to other users' chats, the
admin export, and sharing: a chat holds Answers, and an Answer holds
Document text that only its asker's grants allowed. A user can still
download their own chats. The file sets these; `ENABLE_PERSISTENT_CONFIG=false` makes the file win over
saved settings. Model visibility and capabilities live in Open WebUI's
database, so `make open-webui-reset` means doing the admin setup again.
Open WebUI keeps each user's Keycloak tokens encrypted with
`WEBUI_SECRET_KEY` (`deploy/open-webui/.env`, generated, Git-ignored) and
refreshes the access token before it expires.

`make api` runs uvicorn without its access log, because telemetry would
redact every access line to nothing; each Question is logged as
`answer stream started` and recorded as a `question.asked` audit event.

Known limits: on Linux, `host.docker.internal` does not reach an API bound
to 127.0.0.1; with the API down, a chat shows "Model '' was not found";
an Open WebUI admin can turn Builtin Tools back on, which breaks chats but
reads nothing; the demo corpus is embedded by `make demo-db`, not by the
worker.
```

Add after "at the top level." in `docs/architecture.md`'s "Code layout" section:

```markdown
`service.create_service` is the composition root, the
only code that picks real implementations: it refuses to start without
`KNOWLEDGE_SERVICE_OIDC_ISSUER` or a model key, sends every log line,
uvicorn's included, through `configure_telemetry`, and gives `create_app`
the `OidcVerifier` for that issuer, the `AnswerStreamer` with
`VectorEvidenceSource` (OpenAI embeddings), `OpenAIAnswerModel`,
`ModelSupportJudge`, `CurrentCitations`, and `DatabaseAuditTrail`, the
database-backed stores, and a readiness check that runs `SELECT 1` within
two seconds. Clients open on first use, so the process starts while a
dependency is down, and close on shutdown. `make api` serves it with
`uvicorn --factory`.
```

In `docs/threat-model.md`, replace the row `| Open WebUI | Users | M09-T08 |` with:

```markdown
| Open WebUI, `http://localhost:3300` | Users | Local only (M09-T08), bound to 127.0.0.1. Signs users in through Keycloak's `open-webui` client with S256 PKCE and no local passwords, and sends each chat to the compatible adapter with the signed-in user's own Keycloak access token (`system_oauth`), never a shared key, so the API checks identity, role, and grants as for any client. Keeps those tokens encrypted with a generated key and refreshes them. Its own admin role (the first account) manages Open WebUI's settings; admin access to other users' chats, admin export, and chat sharing are off, because a chat holds Answers that only its asker's grants allowed. Background model calls, tools, web search, and downloads are off |
```

Check: `make docs-check` passes.

## Step 12 — Gates, a deliberate break, and evidence

**No coding in this step.**

Run the gates: `make format-check`, `make lint`, `make typecheck`, `make test-unit`, then `make test-integration` with Keycloak and Redis running. Expected: unit tests 3942 or more, all green.

The deliberate break. In `deploy/open-webui/compose.yaml`, change `"auth_type": "system_oauth"` to `"auth_type": "bearer"`. Run `uv run pytest tests/test_open_webui_config.py -q`: exactly `test_each_chat_carries_the_signed_in_users_own_token` fails. Put it back. If you want to see the real failure, turn Builtin Tools back on in the admin screen and send one chat message: "This parameter is not supported". Then turn it off again.

The invariant to state in your evidence: Open WebUI is only a client. Every chat reaches the API with the signed-in user's own Keycloak token, and the API alone decides what that user may read. The expected failure without it: one credential for everyone (Block 2). Retries: Open WebUI does not retry a failed chat, and the user sends it again; the API does not retry the model either (M06). Authorization is owned by the API, not by Open WebUI's model visibility.

What would falsify the design:

- A chat whose request reached the API with a token that is not the signed-in user's own.
- Bob reading the release-freeze page through any Open WebUI feature.
- A background model call appearing in the API log after `ENABLE_*` were set off.
- A new Open WebUI version that drops `system_oauth` or starts sending other fields: the adapter would refuse every chat, and the pinned digest is what keeps that from happening silently.

Write the evidence in `docs/evidence/M09-T08-integrate-open-webui.md`: what you ran, the outputs of Step 10, the break, the cost, the known limits below, and the reflection.

## Known limits

- The admin setup (Visibility and Capabilities) lives in Open WebUI's database, not in a file. `make open-webui-reset` means doing it again, and an Open WebUI admin can undo it.
- The API runs on the host. On Linux, `host.docker.internal` does not reach an API bound to 127.0.0.1. A containerized API is M12-T03.
- The demo corpus is embedded by `make demo-db`, not by the worker; no worker Job embeds new Chunks yet.
- With the API down, Open WebUI shows "Model '' was not found".
- Open WebUI keeps its own copy of chats, including Answers, outside the service's retention and deletion. A user can download their own; an Open WebUI admin can turn user sharing back on in the admin screens.

## Completion checklist

- [ ] `create_service` builds the API from settings and refuses to start without an issuer or a model key.
- [ ] `make api` serves it; `/health/ready` is ready, and `/openai/v1/models` without a token is 401.
- [ ] Keycloak answers server calls on `keycloak:8080` and still names `localhost:8180` as the issuer.
- [ ] `make demo-db` loads and embeds the demo corpus; a second run says `unchanged`.
- [ ] Open WebUI runs from a pinned image on `127.0.0.1:3300`, signs in only through Keycloak, and sends the user's own token.
- [ ] Admin setup done: the model is Public, every Capability is off.
- [ ] Alice gets a streamed answer with Sources, and a follow-up works.
- [ ] Bob gets the abstention for the engineering page and a cited answer for the public one.
- [ ] Two chat turns produce exactly two `answer stream started` lines.
- [ ] Carol cannot open alice's chats, and nobody can share a chat.
- [ ] New tests pass: 7 + 30 unit, 11 integration. All gates are green.
- [ ] The deliberate break failed exactly one test, and was reverted.
- [ ] `docs/operations.md`, `docs/architecture.md`, `docs/threat-model.md`, and `README.md` are updated, and `make docs-check` passes.
- [ ] Evidence written, with the reflection in your own words.

## Reflection questions

1. Alice clicks "send" and sees a complete answer with sources. What could still go wrong after that moment, which neither she nor Open WebUI would notice? Think about the copy of the chat Open WebUI keeps (Block 7), and about a permission revoked a minute later.
2. Suppose an administrator removes alice from `/engineering` in Keycloak while her Open WebUI session is open. Her next question goes out with a token Open WebUI refreshed. Will that token still say `/engineering`, and when does the change reach the API? What does the 5-minute token lifetime have to do with it?
3. If you upgraded Open WebUI to a newer image and it started sending a new field in every chat, which test would tell you, and when: before or after users notice? What would you add so you learn first?
4. Why did we turn off Open WebUI's tools in its admin screen instead of letting the adapter accept and ignore `tools`? What would a user be promised by an Answer if the field were silently ignored?

Share your implementation or any error output, and I will review it step by step.
