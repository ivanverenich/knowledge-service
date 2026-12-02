# Knowledge service API guide

This guide is for a client of the knowledge service: a script, a web app, or
an OpenAI-compatible tool. It shows how to call the API on a local
deployment without reading the service's code.

The machine-readable contract is `openapi.json` next to this guide, the OpenAPI
3.1 document of the native API, version `1.1.0`. The running service also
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
data: {"version":"2","request_id":"3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34","language":"en"}

id: 1
event: text_delta
data: {"text":"VPN"}

id: 2
event: text_delta
data: {"text":" sessions"}

id: 3
event: text_delta
data: {"text":" disconnect"}

id: 4
event: text_delta
data: {"text":" after"}

id: 5
event: text_delta
data: {"text":" "}

id: 6
event: text_delta
data: {"text":"12"}

id: 7
event: text_delta
data: {"text":" hours"}

id: 8
event: text_delta
data: {"text":"."}

id: 9
event: checking
data: {}

id: 10
event: citation
data: {"evidence_id":"E3280b3ea","document_id":"01a23188-768d-750c-9b01-9d9a4ff82796","title":"vpn-access (all staff)","heading_path":"VPN access (all staff)","source_link":"vpn-access (all staff).md#offset=0-417","excerpt":"VPN access (all staff) Every employee connects to the office network through the company VPN. Install the VPN client from the self-service portal, then sign in with your work account. The VPN…"}

id: 11
event: usage
data: {"input_tokens":522,"output_tokens":39,"total_tokens":561}

id: 12
event: completion
data: {"decision":"answer","reason":null,"message":null,"policy_version":"1"}
```

The events always come in this order:

| Event | How many | What it holds |
|---|---|---|
| `metadata` | exactly 1, first | the protocol `version` (`"2"`), the `request_id`, and the `language` picked for the Question, `"en"` or `"uk"`: an abstention's `message` is in it |
| `text_delta` | any | a piece of the Answer's text; joined, the pieces are the text |
| `checking` | at most 1 | nothing: the model is done and the server is checking its reply |
| `citation` | any | one source of the Answer: Document, title, heading, link, excerpt |
| `usage` | at most 1 | the token counts of the model calls |
| `completion` or `error` | exactly 1, last | how the stream ended |

A client must follow five rules:

- **Check the version.** Stop at a `metadata` version you do not know.
- **Ignore fields you do not know.** A new field inside an event keeps the
  version and raises the API's minor number. `language` came this way in
  `1.1.0`; a server older than that sends no `language`. A client that
  refuses unknown fields stops at such a change.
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
data: {"version":"2","request_id":"6f1c2b8e-4d3a-4b5e-9c7d-2a1b3c4d5e6f","language":"en"}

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
