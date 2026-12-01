# M09-T08 — Integrate Open WebUI evidence

Completed: 2026-12-01.

## Invariant

Open WebUI is only a client. Every chat reaches the API's OpenAI-compatible
adapter (`/openai/v1`) with the signed-in user's own Keycloak access token
(`auth_type: system_oauth`), never a shared key, and the API alone decides
what that user may read. Open WebUI's own model visibility decides only
which model a user may pick.

## Owners

- Choosing the real implementations: `create_service` in
  `src/knowledge_service/service.py`, the composition root, served by
  `make api` with `uvicorn --factory`. It refuses to start without
  `KNOWLEDGE_SERVICE_OIDC_ISSUER` or a model key.
- Identity, roles, grants, citations, audit, and retries: the API, as before
  (M06, M07). Open WebUI does not retry a failed chat; the user sends it
  again. The API does not retry the model.
- Sign-in, token storage, and token refresh: Open WebUI and Keycloak, through
  the realm's `open-webui` client (code flow with S256 PKCE).
- How sources look in Open WebUI: `compatibility/citations.py`, changed here
  (see "Findings").

## Expected failure

Without the invariant, one credential for everyone: the API could not tell
alice from bob, and per-user access would become whatever the key may read.
With it, the failures stay visible: a chat Open WebUI enriches with
parameters the adapter does not support is refused with 400
`unsupported_parameter`, and with the API down a chat shows
"Model '' was not found". Nothing is invented.

## What changed

| File | Change |
|---|---|
| `src/knowledge_service/settings.py` | `oidc_issuer`, `oidc_audience`, `oidc_trusted_clients` |
| `src/knowledge_service/service.py` | New: `create_service`, `database_ready`, `ServiceConfigurationError`; telemetry for uvicorn's loggers, except one silenced on purpose |
| `pyproject.toml`, `uv.lock` | `uvicorn>=0.55.0,<1` (0.55.0 installed) |
| `deploy/keycloak/compose.yaml` | `KC_HOSTNAME_BACKCHANNEL_DYNAMIC: "true"` |
| `deploy/keycloak/knowledge-service-realm.json` | The `open-webui` client's redirect URI, web origin, and logout address move from port 3000 to 3300 |
| `deploy/open-webui/compose.yaml` | New: Open WebUI v0.13.5 pinned by digest on `127.0.0.1:3300`, Keycloak-only sign-in, one `system_oauth` connection, background calls, sharing, admin chat access, downloads, and web search off |
| `deploy/open-webui/demo-corpus/`, `principal-directory.json` | New: one public and one `/engineering` Document |
| `scripts/seed_demo_corpus.py`, `scripts/open_webui_env.py` | New: the demo seed and the session secret |
| `Makefile` | `demo-db`, `api`, `open-webui-up`, `open-webui-down`, `open-webui-reset` |
| `src/knowledge_service/compatibility/citations.py` | Closing `)` and `]` bare, no character references outside a link's text |
| Tests | New `test_service.py` (7), `test_open_webui_config.py` (30), `test_service_integration.py` (5), `test_demo_corpus_integration.py` (6); `test_compatible_citations.py` 55 → 58; Keycloak tests on port 3300 |
| Docs | `operations.md` "Local Open WebUI", `architecture.md`, `threat-model.md`, `README.md`, both lesson guides |

## Port 3300 instead of 3000

Open WebUI's usual port 3000 is held on this Mac by a Next.js dev server,
which listens on IPv6 (`*:3000`). Docker could still bind `127.0.0.1:3000`,
but `localhost` resolves to `::1` first, so `curl http://localhost:3000/health`
answered Next.js's 307. The learner wanted the dev server to keep 3000, so
Open WebUI moved to 3300. Because Keycloak imports the realm only into an
empty volume, `make keycloak-reset` and `make keycloak-up` applied the new
redirect URI; this also generated new demo passwords and a new client
secret. Port 3000 now plays the "other port" in
`test_a_code_is_never_sent_to_an_unregistered_redirect`.

## Step 10: the main check, in a real browser

Run on 2026-12-01 with Keycloak 26.8.1, PostgreSQL in
`knowledge-service-postgres` (database `knowledge_service_demo`), the API on
`127.0.0.1:8000`, and Open WebUI on `127.0.0.1:3300`.

| Check | Result |
|---|---|
| Back channel from Keycloak's network | issuer `http://localhost:8180/realms/knowledge-service`, token endpoint `http://keycloak:8080/...` |
| `make demo-db`, first run | `public: 1 created`, `engineering: 1 created`, both Documents `published` |
| `make demo-db`, second run | four lines `unchanged` |
| `/health/ready`; `/openai/v1/models` without a token | `{"status":"ready"}`; 401 `unauthenticated` in OpenAI's shape |
| Sign-in page | only "Continue with Keycloak"; redirect to `localhost:8180` with `redirect_uri=http://localhost:3300/oauth/oidc/callback` and `code_challenge_method=S256` |
| carol signs in first | becomes Open WebUI admin |
| Admin setup | Visibility Public (`principal_id: "*"`); every Features switch off, `builtin_tools: false` |
| alice, "When does the release freeze start?" | "The weekly release freeze starts every Thursday at 16:00 Kyiv time." with Sources `release-freeze — Release freeze` |
| alice, follow-up "Which incidents may still be deployed during it?" | "only fixes for incidents of severity 1 or 2", same source |
| Two chat turns | exactly two new `answer stream started` lines (5 → 7); no title, tag, or follow-up calls |
| alice, "What does VPN error 4031 mean?" | cited answer; source shown as `vpn-access (all staff) — VPN access (all staff)` after the fix, `&#40;all staff&#41;` before |
| bob, release freeze | "The documents do not contain enough to answer this." |
| bob, VPN error 4031 | cited answer from the public page |
| alice shares a chat (`POST /api/v1/chats/{id}/share`) | 401; downloading her own chats 200 |
| carol lists, opens, or exports alice's chats | 401, 401, 401 |

Before the browser, the same Questions went through the API directly with
real Keycloak tokens for alice and bob (`tests/keycloak_flow.log_in`), with
the same outcomes. Each Answer arrived as one content delta: the stream holds
the text until the native decision (M09-T06).

## Findings

1. **Open WebUI shows character references as typed.** M09-T07 wrote a
   title's `\ ( ) [ ]` as `&#92;` `&#40;` `&#41;` `&#91;` `&#93;`, which its
   CommonMark tests decode. Open WebUI v0.13.5 decodes none, not even
   `&amp;`. Probes, made by editing an Answer's text in the chat, showed:
   `\(b\)` and `\[x\]` are math; a lone `\(` or `\[` without its closer is
   text; `\\(x\\)` is text outside a link; inside a link's text, a bare
   bracket after a backslash (`\\[y\\]`) is math. Fix: escape every ASCII
   punctuation mark with a backslash except `)` and `]`, which stay bare;
   inside a link's text, paired brackets stay bare and an unpaired one, or
   one right after a backslash, stays a character reference. The final
   rendering was checked in Open WebUI for 14 titles, with and without a
   link: no formula, no link from a title, and only the rare bracket cases
   show `&#93;`.
2. **`--no-access-log` came back.** uvicorn silences its access logger by
   removing its handlers and its propagation, and writes access lines while
   `hasHandlers()` is true. Re-routing that logger to the root handler turned
   them on again, as `[redacted]` lines. `create_service` now skips a logger
   with no handlers that does not propagate;
   `test_a_server_logger_silenced_on_purpose_stays_silent` failed without it.
3. **The admin screen differs from the guide's first draft.** v0.13.5 shows
   the model's capabilities under "Features", "Builtin Tools" among them,
   and the switches move as they are clicked. The guide and
   `docs/operations.md` now say so.

## Deliberate break (Step 12)

`"auth_type": "system_oauth"` changed to `"bearer"` in
`deploy/open-webui/compose.yaml`: exactly
`test_each_chat_carries_the_signed_in_users_own_token` failed (1 failed,
29 passed); restored, 30 passed. Two further breaks proved the new tests:
removing the silenced-logger skip failed exactly the new `test_service.py`
test, and removing the backslash rule in `_paired_brackets` failed exactly
the `Formula` case of `test_a_title_is_never_read_as_math`.

## Cost and external calls

The whole Step 10 run, API-level and browser, made 11 Questions: 11
embedding calls (91 tokens of `text-embedding-3-small`) and 20 calls to
`gpt-5.4-mini-2026-03-17` (11 Answers, 9 support checks; 2 abstentions
needed no check): 8,686 input and 1,175 output tokens, about $0.012 at the
configured $0.75 and $4.50 per million. The demo seed embedded two short
Documents once; its second run sent nothing. Answer latency per model call
was 0.8–3.3 s; whole streams took 1.5–5.3 s.

## Gates

| Command | Result |
|---|---|
| `uv run pytest tests/test_service.py -q` | 7 passed |
| `uv run pytest tests/test_open_webui_config.py -q` | 30 passed |
| `uv run pytest tests/test_compatible_citations.py -q` | 58 passed |
| New integration files, Keycloak running | 11 passed, none skipped |
| `make format-check`, `make lint`, `make typecheck` | passed, 0 pyright errors |
| `make test-unit` | 3946 passed |
| `make test-integration` (Keycloak, Redis, PostgreSQL running) | 963 passed |
| `make docs-check`, `git diff --check` | passed |
| `pre-commit run --files` on every changed and new file | passed, gitleaks included |

One earlier full unit run, at load average 44, failed the untouched timing
test `test_support.py::test_splitting_a_long_run_of_dots_takes_linear_time`
(0.5 s bound); alone it passed two of three times, and it passed in the
final run at load 4.

## Completion review

Two independent reviewers ran on the finished worktree, one per axis.

- **Spec:** no blocking gap. Every "Create" block in the guide matches its
  file byte for byte (11 files), every described edit is present, port 3300
  is used everywhere except the intended refused case and the old M07
  lessons, test counts match (7, 30, 58 unit; 11 integration collected), and
  the English and Ukrainian guides have the same 37 code blocks.
- **Standards:** no blocking violation. Ruff, pyright, and 116 unit tests
  passed; secrets only through `${NAME:?...}` and Git-ignored generated
  files; Compose binds 127.0.0.1 only. A fuzz of every title of one to four
  characters from `[]()\!*_<a`&`, with and without a link, rendered with
  markdown-it found no extra link, image, HTML, emphasis, changed text, or
  odd backslash before a bare `)` or `]`.

Non-blocking observations, left as they are:

1. A linked title ending in a backslash ends its link text with an
   escaped backslash, so the link's own closing bracket follows it. No bracket after a
   backslash can open a pair, so no math was found; no test covers it.
2. In a link's text, `\(x\)` renders as `\\\(x\\)`. Open WebUI's quirk
   was seen with brackets only; parentheses in link text were not probed.
3. `create_service` configures telemetry before it validates the issuer and
   model key, so a refused configuration still changes process logging.
4. The `SERVER_LOGGERS` comment says uvicorn's loggers do not propagate;
   `uvicorn.error` does by default.

## Documentation

`docs/operations.md` has "Local Open WebUI": start order, the network-names
table, the admin setup, private chats, logs, and known limits.
`docs/architecture.md` describes `service.create_service`.
`docs/threat-model.md` has the Open WebUI entry point, Keycloak's row
without "later", `create_service` in the former "no production entry point"
limits, the back channel resolved for Open WebUI, Open WebUI's own copy of
chats as a new limit, and the sources rule in the rendering row. `README.md`
lists the five targets.

## Known limits

- The admin setup (Visibility and Features) lives in Open WebUI's database,
  not in a file: `make open-webui-reset` means doing it again, and an Open
  WebUI admin can undo it.
- Open WebUI keeps its own copy of chats, Answers included, outside the
  service's retention, deletion, and revocation.
- The API runs on the host; on Linux `host.docker.internal` does not reach
  an API bound to 127.0.0.1 (a containerized API is M12-T03).
- The demo corpus is embedded by `make demo-db`, not by the worker.
- With the API down, Open WebUI shows "Model '' was not found".
- An unpaired bracket in a linked source title shows as `&#93;`; no
  automated test runs Open WebUI's renderer, so a new version may render
  differently.
- uvicorn's own start and stop lines print as `[redacted]`, because
  telemetry redacts their arguments.

## What would falsify the design

- A chat request reaching the API with a token that is not the signed-in
  user's own.
- Bob reading the release-freeze page through any Open WebUI feature.
- A background model call in the API log after the `ENABLE_*` settings were
  turned off.
- A new Open WebUI version that drops `system_oauth` or sends other fields;
  the pinned digest keeps that from happening silently.
- A source title that Open WebUI shows as a link, an image, HTML, emphasis,
  or math.

## Reflection (draft for the learner to rewrite)

1. After alice sees a complete answer, Open WebUI keeps a copy of it. If her
   grant is revoked a minute later, the API refuses the next Question, but
   the stored chat still shows the old Answer; nothing in the service can
   withdraw it.
2. If an administrator removes alice from `/engineering`, Open WebUI's next
   refresh gets a new access token from Keycloak, which carries the groups
   as they are at refresh time. So the change reaches the API within the
   5-minute token lifetime, at the latest at the next refresh.
3. A new field in every chat would fail at the adapter with 400 on the first
   chat, after a user notices. `test_open_webui_config.py` pins the image
   digest, so the upgrade itself is a reviewed change; a recorded real
   request from the new image, replayed against the adapter in a test,
   would tell us first.
4. Accepting and ignoring `tools` would tell Open WebUI that our model can
   call them, and a user would believe an Answer could use Open WebUI's
   notes or calendar. Refusing keeps the contract honest; the admin setting
   removes the field instead.

Claude implemented all steps at the learner's request, ran Step 10 in the
learner's browser, and drafted the evidence and reflection, which the
learner should rewrite in their own words.
