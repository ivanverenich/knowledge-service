# Operations model

## Environments

| Environment | Purpose | Data/model policy |
|---|---|---|
| Local | rapid implementation and failure exercises | synthetic/public data; managed or local models |
| CI | deterministic verification | fixtures and fakes; no production credentials |
| Staging | migrations, deployment, integration, evaluation | sanitized corpus and restricted credentials |
| Production | reference organizational deployment | private subnets, managed secrets, redacted telemetry |

## Service objectives

- Retrieval p95 below 750 ms under the defined ten-user-plus-ingestion load.
- Time to first streamed token p95 below 3 seconds, reporting provider latency separately.
- Typical managed Answer cost below approximately US$0.05 using configurable price data.
- Zero unauthorized Candidate, Evidence, Answer, or Citation exposure.

## Telemetry

Use OpenTelemetry for traces and metrics and structured JSON logs with shared request, Conversation, Synchronization Run, Evaluation Run, and job identifiers. A content manager starts a Source's synchronization with `POST /v1/sources/{source_id}/synchronizations` (202 when it queues a Job, 200 with the Job already open) and follows it with `GET /v1/sources/{source_id}/synchronizations`. Each Job attempt's stage, counters, warnings, heartbeat, and outcome are stored in `job_attempts` and shown by `GET /v1/jobs/{job_id}` for synchronization Jobs; a running attempt whose heartbeat stops moving is the sign of a dead worker. Each `make worker-relay` pass first fails the attempts of stale Jobs (silent for five minutes) with `worker_lost` and of orphaned ones (published 30 minutes ago and never taken up) with `delivery_lost`; a Job that failed with no retry planned is listed by `GET /v1/job-decisions` until an administrator retries or cancels it. Collect queue depth, run age, retry counts, retrieval-stage latency, Candidate counts, model tokens, estimated cost, streaming cancellation, and provider errors. Production content fields are redacted by default.

## Recovery and failure ownership

Migrations need a database role that may create the `vector` extension: pgvector is not a trusted extension, so locally that is the superuser and on a managed service its administrative role. Every external call has one owner for timeout, retry, and idempotency. A failed Job comes back, and each enabled Source's next synchronization is queued, only through `make worker-relay`, which recovers stale and orphaned Jobs, then queues due retries and due synchronizations, before it publishes, so run it on a schedule more often than `KNOWLEDGE_SERVICE_SYNCHRONIZATION_INTERVAL_MINUTES` (60 by default). The worker (`make worker`) runs `synchronize_source` and purge Jobs; it refuses to start without `KNOWLEDGE_SERVICE_REDIS_URL`, and reads Source principals through the JSON file `KNOWLEDGE_SERVICE_PRINCIPAL_DIRECTORY_FILE` (`{"issuer": ..., "users": {...}, "groups": {...}}`); without it only items a Source marks public are readable. A local-folder Source's readers are the Source row's `default_public` and `default_principals`; by default nobody may read. A synchronization message may run for 30 minutes; one cut off resumes from its checkpoint. A Source with a change feed gets a full pass every `KNOWLEDGE_SERVICE_FULL_SYNCHRONIZATION_INTERVAL_HOURS` (24 by default) and incremental passes between. A worker killed mid-pass is recovered without help (drilled in M08-T16 by ending `make worker` with `os._exit` before one record): after five silent minutes `make worker-relay` fails the attempt as `worker_lost`, requeues it at its retry time, and the retry resumes from the last committed page; Redis may still hold the dead worker's message, and its redelivery runs nothing. An item whose `web_url` changes gets new Chunks, which need their embeddings published again. A synchronization pass takes its Source's lease in Redis first; while Redis is down no pass starts, and its Job is retried later. Queue delivery is at least once. Database transitions make availability and checkpoint changes durable: a synchronization pass that fails resumes on its next attempt from its last committed page, if that pass started at most an hour ago, and otherwise starts over. The hour counts from when the pass first started, not from its last attempt. Every attempt must observe the Source at a later time than the one before it, because the fence refuses the same observation time twice. A resumed pass does not read the pages before its checkpoint again, so a change on them waits for the next pass. Backups are incomplete until a restore drill proves recovery. Schema changes use expand/migrate/contract sequencing.

## Deployment path

Docker Compose supports local API, worker, PostgreSQL, Redis, Keycloak, Open WebUI, and observability. AWS uses public Open WebUI/edge and private ECS tasks, RDS PostgreSQL, ElastiCache, Secrets Manager, and telemetry exporters. Terraform produces ephemeral staging/portfolio environments with budget alarms and teardown instructions. Kubernetes is a later Helm-based deployment to `kind`, followed by an optional ephemeral EKS exercise.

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
3. `make redis-up`, then `make api`: the API on `127.0.0.1:8000`. It
   keeps rate limits in Redis and refuses to start without it.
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
