# Makefile for the knowledge_service RAG project.
#
# The single command you need to remember is `make do_good`: it prints a menu of
# every documented command below and runs whichever one you pick. Individual
# targets keep working exactly as before (CI and pre-commit call them directly),
# and a bare `make` opens the same menu.

# Bare `make` shows the command menu.
.DEFAULT_GOAL := do_good

.PHONY: do_good setup format format-check lint typecheck test-unit test-integration ml-check keycloak-up keycloak-down keycloak-reset redis-up redis-down worker worker-ready worker-ping worker-relay demo-db eval-corpus eval-corpus-manifest public-corpus public-corpus-manifest eval-drafts eval-review eval-release api open-webui-up open-webui-down open-webui-reset openapi token check hooks-install hooks docs-check

# ---------------------------------------------------------------------------
# Command menu
# ---------------------------------------------------------------------------

# Interactive launcher. It lists every target that carries a `## description`,
# so to add an item to the menu you only document the target:
#
#   my-target: ## Short description shown in the menu
#   	the command to run
#
# This target has no `##` description on purpose, so it never lists itself.
do_good:
	@cmds="$$(grep -E '^[a-zA-Z0-9_.-]+:.*## ' Makefile | sed -E 's/^([^:]+):[[:space:]]*##[[:space:]]*(.*)$$/\1\t\2/')"; \
	if [ -z "$$cmds" ]; then \
		echo "  No documented commands found."; \
		exit 1; \
	fi; \
	total=$$(printf '%s\n' "$$cmds" | wc -l | tr -d ' '); \
	printf '\n  Available commands:\n\n'; \
	printf '%s\n' "$$cmds" | awk -F'\t' '{ printf "   %2d) %-18s %s\n", NR, $$1, $$2 }'; \
	printf '\n   %2d) %-18s %s\n' 0 "quit" "Exit without running anything"; \
	printf '\n  Choose a command: '; \
	read -r choice; \
	case "$$choice" in \
		""|0|q|Q) printf '\n  Cancelled.\n'; exit 0 ;; \
	esac; \
	case "$$choice" in \
		*[!0-9]*) printf '\n  "%s" is not a valid choice.\n' "$$choice"; exit 1 ;; \
	esac; \
	if [ "$$choice" -lt 1 ] || [ "$$choice" -gt "$$total" ]; then \
		printf '\n  "%s" is out of range (1-%s).\n' "$$choice" "$$total"; \
		exit 1; \
	fi; \
	target=$$(printf '%s\n' "$$cmds" | sed -n "$${choice}p" | cut -f1); \
	printf '\n  Running: make %s\n\n' "$$target"; \
	$(MAKE) --no-print-directory "$$target"

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

setup: ## Create/refresh the local virtualenv from the lockfile
	uv sync --locked

# ---------------------------------------------------------------------------
# Formatting and linting
# ---------------------------------------------------------------------------

format: ## Auto-format the code with ruff
	uv run ruff format .

format-check: ## Check formatting without changing files
	uv run ruff format --check .

lint: ## Run ruff lint checks
	uv run ruff check .

typecheck: ## Run pyright static type checks
	uv run pyright

# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

test-unit: ## Run fast deterministic unit tests (no network)
	uv run pytest -m "not integration and not live"

# Integration tests skip themselves without KNOWLEDGE_SERVICE_TEST_DATABASE_URL.
# When it is unset, the URL is built from the local Docker container, so the
# password is read at run time and never stored in a file.
# The Redis tests use the local container's database 15 unless
# KNOWLEDGE_SERVICE_TEST_REDIS_URL says otherwise, so run `make redis-up` first.
TEST_DB_CONTAINER ?= knowledge-service-postgres
TEST_REDIS_URL ?= redis://127.0.0.1:6380/15

test-integration: ## Run integration tests (needs services)
	@url="$$KNOWLEDGE_SERVICE_TEST_DATABASE_URL"; \
	if [ -z "$$url" ]; then \
		url="$$(uv run python scripts/test_database_url.py "$(TEST_DB_CONTAINER)")"; \
	fi; \
	if [ -z "$$url" ]; then \
		echo "No test database: set KNOWLEDGE_SERVICE_TEST_DATABASE_URL or start the $(TEST_DB_CONTAINER) container."; \
		exit 1; \
	fi; \
	KNOWLEDGE_SERVICE_TEST_DATABASE_URL="$$url" \
	KNOWLEDGE_SERVICE_TEST_REDIS_URL="$${KNOWLEDGE_SERVICE_TEST_REDIS_URL:-$(TEST_REDIS_URL)}" \
	uv run pytest -m "integration and not live"

ml-check: ## Type-check and test the local BGE-M3 and reranker servers (Python 3.12)
	cd ml/bge_m3_server && uv run pyright && uv run pytest -q

# ---------------------------------------------------------------------------
# Local identity provider
# ---------------------------------------------------------------------------

# Keycloak for local work only (M07-T02). Its secrets live in
# deploy/keycloak/.env, created on the first `keycloak-up` and ignored by Git.
# The realm is imported only into an empty volume, so new secrets beside an
# old volume would not match the stored passwords: `keycloak-up` refuses that.
KEYCLOAK_COMPOSE = docker compose -f deploy/keycloak/compose.yaml
KEYCLOAK_PROJECT = knowledge-service-keycloak
KEYCLOAK_VOLUME = $(KEYCLOAK_PROJECT)_keycloak-data

keycloak-up: ## Start the local Keycloak, creating its secrets on first use
	@if [ ! -f deploy/keycloak/.env ] && docker volume inspect $(KEYCLOAK_VOLUME) >/dev/null 2>&1; then \
		echo "deploy/keycloak/.env is gone but Keycloak's volume still holds a realm made with it; run make keycloak-reset"; \
		exit 1; \
	fi
	uv run python scripts/keycloak_env.py
	$(KEYCLOAK_COMPOSE) up -d --wait

keycloak-down: ## Stop the local Keycloak and keep its users and keys
	docker compose -p $(KEYCLOAK_PROJECT) down

# By project name, not by file, so it works even when .env is missing.
keycloak-reset: ## Remove the local Keycloak, its volume, and its secrets
	docker compose -p $(KEYCLOAK_PROJECT) down -v
	rm -f deploy/keycloak/.env

# ---------------------------------------------------------------------------
# Local queue: Redis and the worker
# ---------------------------------------------------------------------------

# Redis for local work only (M08-T01). It holds no secret and listens on
# 127.0.0.1 only. The worker reads KNOWLEDGE_SERVICE_REDIS_URL, which
# defaults here to that container.
REDIS_COMPOSE = docker compose -f deploy/redis/compose.yaml
REDIS_PROJECT = knowledge-service-redis
LOCAL_REDIS_URL ?= redis://127.0.0.1:6380/0
WORKER_ENV = KNOWLEDGE_SERVICE_REDIS_URL="$${KNOWLEDGE_SERVICE_REDIS_URL:-$(LOCAL_REDIS_URL)}"
# Running Jobs and relaying them reads PostgreSQL too. When
# KNOWLEDGE_SERVICE_DATABASE_URL is unset, the URL is built from the local
# container at run time, so its password never lands in a file.
WORKER_DB_ENV = KNOWLEDGE_SERVICE_DATABASE_URL="$${KNOWLEDGE_SERVICE_DATABASE_URL:-$$(uv run python scripts/test_database_url.py $(TEST_DB_CONTAINER))}"

redis-up: ## Start the local Redis for the worker queue
	$(REDIS_COMPOSE) up -d --wait

redis-down: ## Stop the local Redis; its queues are emptied
	docker compose -p $(REDIS_PROJECT) down

# The worker runs from .venv directly, not through `uv run`: uv passes Ctrl+C
# on to Dramatiq, which already got it from the terminal, and a second signal
# makes Dramatiq kill its worker instead of stopping it gracefully. The sync
# first keeps .venv current, as `uv run` would.
worker: ## Run one worker process that reads every queue
	@uv sync --locked --quiet
	@$(WORKER_ENV) $(WORKER_DB_ENV) .venv/bin/dramatiq knowledge_service.worker.main --processes 1 --threads 2

worker-ready: ## Exit 0 only when the worker's Redis broker answers
	@$(WORKER_ENV) uv run python -m knowledge_service.worker.health

worker-ping: ## Queue one harmless ping for a running worker
	@$(WORKER_ENV) uv run python -m knowledge_service.worker.actors

worker-relay: ## Queue due retries, then publish Jobs no message names yet (one pass)
	@$(WORKER_ENV) $(WORKER_DB_ENV) uv run python -m knowledge_service.worker.relay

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

# The evaluation corpus gets a database of its own, beside the demo one and
# never the test database. EVAL_DATABASE_URL replaces the built URL.
EVAL_DB ?= knowledge_service_eval
EVAL_URL = url="$${EVAL_DATABASE_URL:-}"; \
	if [ -z "$$url" ]; then \
		url="$$(uv run python scripts/test_database_url.py $(TEST_DB_CONTAINER))" || exit 1; \
		url="$${url%/*}/$(EVAL_DB)"; \
	fi

eval-corpus: ## Check the private corpus against its manifest, then ingest it into its own database
	@if [ -z "$$EVAL_DATABASE_URL" ]; then \
		docker exec $(TEST_DB_CONTAINER) sh -c 'psql -U "$$POSTGRES_USER" -d postgres -Atc "SELECT datname FROM pg_database" | grep -qx $(EVAL_DB) || createdb -U "$$POSTGRES_USER" $(EVAL_DB)' || exit 1; \
	fi
	@$(EVAL_URL); \
	KNOWLEDGE_SERVICE_DATABASE_URL="$$url" uv run alembic upgrade head && \
	KNOWLEDGE_SERVICE_DATABASE_URL="$$url" uv run python scripts/import_private_corpus.py

eval-corpus-manifest: ## Rewrite the committed corpus manifest from the private export
	uv run python scripts/import_private_corpus.py --write-manifest

public-corpus: ## Download the pinned public Kubernetes corpus and verify every file
	uv run python scripts/fetch_public_corpus.py

public-corpus-manifest: ## Rewrite the public corpus manifest from its selection
	uv run python scripts/fetch_public_corpus.py --write-manifest

eval-drafts: ## Generate (or resume) candidate Evaluation Cases; paid unless ARGS="--dry-run"
	uv run python scripts/generate_candidate_cases.py $(ARGS)

eval-review: ## Add new drafts to the review file and write its worksheet (free, offline)
	uv run python scripts/review_candidate_cases.py prepare $(ARGS)

eval-release: ## Release the reviewed cases as the next dataset version (free, offline)
	uv run python scripts/review_candidate_cases.py release $(ARGS)

# From .venv directly, like the worker, so Ctrl+C stops uvicorn gracefully.
# No access log: telemetry would redact each line to nothing (M07-T12).
api: ## Serve the API on 127.0.0.1:8000 against the demo database (needs redis-up)
	@uv sync --locked --quiet
	@$(DEMO_URL); \
	KNOWLEDGE_SERVICE_DATABASE_URL="$$url" \
	KNOWLEDGE_SERVICE_OIDC_ISSUER="$${KNOWLEDGE_SERVICE_OIDC_ISSUER:-$(LOCAL_ISSUER)}" \
	KNOWLEDGE_SERVICE_REDIS_URL="$${KNOWLEDGE_SERVICE_REDIS_URL:-$(LOCAL_REDIS_URL)}" \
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

# ---------------------------------------------------------------------------
# Combined checks and git hooks
# ---------------------------------------------------------------------------

check: ## Run the full local gate (format, lint, types, tests + coverage)
	uv run ruff format --check .
	uv run ruff check .
	uv run pyright
	uv run pytest --cov=knowledge_service --cov-report=term-missing

hooks-install: ## Install the git pre-commit hooks
	uv run pre-commit install

hooks: ## Run every pre-commit hook against all files
	uv run pre-commit run --all-files

docs-check: ## Validate the documentation under docs/
	uv run python scripts/validate_docs.py
