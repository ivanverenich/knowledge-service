# knowledge-service learning project

This repository currently contains the implementation curriculum for a standalone, permission-aware, bilingual organizational knowledge service. It deliberately contains no application scaffold: creating the repository and the first executable slice are learning tasks.

Start with [the curriculum index](docs/curriculum/README.md). Read [the domain language](CONTEXT.md), [architecture](docs/architecture.md), [security model](docs/security.md), [evaluation strategy](docs/evaluation.md), and [operations model](docs/operations.md) as their tasks become unblocked—not all at once.

## Intended outcome

The completed system will ingest local documents and Confluence, normalize content and access rules, index English and Ukrainian text, and answer questions with verified citations. It will expose a native API and an OpenAI-compatible adapter for Open WebUI. The core remains deterministic; agent, MCP, Kubernetes, vLLM, and QLoRA work arrives as measured extensions.

## Planning constraints

- Dependency-ordered rather than calendar-ordered.
- Tasks target 30–90 minutes and end with observable evidence.
- The critical path is sized for roughly twelve intensive weeks; overflow work is marked optional.
- Python 3.14 is the application runtime. Python 3.12 is the specialized ML/vLLM runtime.
- The application starts with managed OpenAI models, then proves local and alternative adapters against the same contracts.
- English and Ukrainian, including cross-language retrieval, are evaluated separately.

## Navigation

- [Curriculum and next-task procedure](docs/curriculum/README.md)
- [Roadmap and milestone dependencies](docs/curriculum/ROADMAP.md)
- [Task execution guide](docs/curriculum/TASK-GUIDE.md)
- [Architecture](docs/architecture.md)
- [Security](docs/security.md)
- [Evaluation](docs/evaluation.md)
- [Operations](docs/operations.md)
- [Primary-source research](docs/research/primary-sources.md)
- [Architectural decisions](docs/adr/README.md)
- [Reference-project lessons](docs/reference-project-lessons.md)
- [API guide and OpenAPI contract](docs/api/README.md)

## Scope guardrail

These files describe work; they are not the finished implementation. Do not skip a task merely because a later document shows the intended design. The purpose is to reproduce the reasoning, tests, failure evidence, and operational understanding one small checkpoint at a time.

## Developer commands

Run the development loop through a single entry point, the repository
`Makefile`:

```text
make do_good
```

That prints a numbered menu of every documented command and runs the one you
choose. A bare `make` opens the same menu, so the only command you need to
remember is `make do_good`.

The individual targets stay available for scripts and CI; run them directly when
you already know what you want:

```text
make setup             Sync the locked development environment
make format            Format source and test files
make format-check      Check formatting without modifying files
make lint              Run Ruff linting
make typecheck         Run Pyright
make test-unit         Run deterministic unit tests
make test-integration  Run non-live integration tests
make check             Run every non-live quality gate with coverage
make docs-check        Validate the documentation under docs/
make keycloak-up       Start the local Keycloak (creates its secrets once)
make keycloak-down     Stop the local Keycloak, keeping its users and keys
make keycloak-reset    Remove the local Keycloak, its volume, and its secrets
make demo-db           Create and migrate the demo database, then load and embed the demo corpus
make api               Serve the API on 127.0.0.1:8000 against the demo database (needs redis-up)
make open-webui-up     Start the local Open WebUI on http://localhost:3300 (needs keycloak-up)
make open-webui-down   Stop the local Open WebUI and keep its users and chats
make open-webui-reset  Remove the local Open WebUI, its volume, and its secret
make openapi           Regenerate docs/api/openapi.json from the app
make token             Print a five-minute local access token (WHO=alice, bob, or carol)
```

The local Keycloak (`deploy/keycloak/`) serves the `knowledge-service` realm at
`http://localhost:8180` for development only. `make keycloak-up` writes random
secrets to the Git-ignored `deploy/keycloak/.env` on first use; the demo users'
passwords are read from there. The realm is imported only into an empty volume,
so if that file is lost or edited, run `make keycloak-reset` and then
`make keycloak-up`. Keycloak briefly locks a user after quick failed logins;
wait a minute or reset.

To chat with the knowledge base in a browser, follow
[Local Open WebUI](docs/operations.md#local-open-webui): `make keycloak-up`,
`make demo-db`, `make redis-up`, `make api`, then `make open-webui-up`, and finish the one-time
admin setup described there.

Example of a direct command: UV_CACHE_DIR=/tmp/uv-cache-rag-project make test-unit

The menu is built from the `## description` comment on each target, so a new
command shows up in it automatically once you document it:

```make
my-task: ## Short description shown in the menu
	the command to run
```

## Pre-commit hooks

Install the repository hook once per clone:

```text
UV_CACHE_DIR=/tmp/uv-cache-rag-project make hooks-install
```

After installation, the configured hooks run automatically when you commit.
Run them manually across the repository when you want early feedback:

```text
UV_CACHE_DIR=/tmp/uv-cache-rag-project make hooks
```

If a hook reformats a file or fails, review the result, stage any intended
changes, and commit again. The manual command checks all files; the Git hook
normally checks files included in the commit.
