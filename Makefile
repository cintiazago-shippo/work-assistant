# Work Assistant — developer commands. Run `make help`.
SHELL := /bin/bash
.DEFAULT_GOAL := help

BACKEND := backend
DESKTOP := desktop
HAS_BACKEND := $(wildcard $(BACKEND)/pyproject.toml)
HAS_DESKTOP := $(wildcard $(DESKTOP)/package.json)

# Local settings: copy .env.example to .env to change ports (check them with `make ports`).
-include .env

# Development ports. Unusual on purpose so they don't clash with other projects.
WA_DB_PORT ?= 54330
WA_RENDERER_PORT ?= 51730
WA_BACKEND_DEV_PORT ?= 58765
export WA_DB_PORT WA_RENDERER_PORT WA_BACKEND_DEV_PORT
export WA_DATABASE_URL ?= postgresql+psycopg://work_assistant:work_assistant@127.0.0.1:$(WA_DB_PORT)/work_assistant
export WA_TEST_DATABASE_URL ?= postgresql+psycopg://work_assistant:work_assistant@127.0.0.1:$(WA_DB_PORT)/work_assistant_test

.PHONY: help
help: ## Show available commands
	@grep -hE '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- setup
# The desktop build tools (Vite 8, electron-vite) need Node 22.12+ (see .nvmrc).
NODE_MIN := 22.12.0

.PHONY: check-node
check-node:
	@command -v node >/dev/null || { echo "Node.js is not installed. Install Node 22: brew install node@22 (or nvm/fnm: see .nvmrc)"; exit 1; }
	@node -e 'const [a,b]=process.versions.node.split(".").map(Number),[x,y]="$(NODE_MIN)".split(".").map(Number); process.exit(a>x||(a===x&&b>=y)?0:1)' \
		|| { echo "Node $$(node --version) is too old: the desktop app needs Node $(NODE_MIN) or newer."; \
		     echo "  Homebrew: brew install node@22 && brew link --overwrite node@22"; \
		     echo "  nvm/fnm:  nvm install && nvm use   (reads .nvmrc)"; \
		     echo "Then reinstall: rm -rf desktop/node_modules && make setup"; exit 1; }

# The electron npm package downloads the Electron app in an install script. If that was
# skipped (npm ignore-scripts, network/proxy), download it now with a clear error.
.PHONY: check-electron
check-electron:
	@cd $(DESKTOP) && node -e 'require("electron")' >/dev/null 2>&1 || { \
		echo "Electron is not downloaded yet; downloading it now..."; \
		node node_modules/electron/install.js || { \
			echo "Electron download failed. Check your network/proxy (it downloads from github.com)"; \
			echo "and that 'npm config get ignore-scripts' prints false, then run: make setup"; exit 1; }; }

setup: ## Install all dependencies (backend + desktop) and git hooks
ifneq ($(HAS_BACKEND),)
	cd $(BACKEND) && uv sync
endif
ifneq ($(HAS_DESKTOP),)
	@$(MAKE) --no-print-directory check-node
	cd $(DESKTOP) && npm ci
	@$(MAKE) --no-print-directory check-electron
endif
	@command -v pre-commit >/dev/null && pre-commit install || echo "pre-commit not installed: 'brew install pre-commit' then re-run 'make setup'"

# ---------------------------------------------------------------- ports
.PHONY: ports
ports: ## Show whether the development ports are free on this machine
	@for entry in "WA_DB_PORT=$(WA_DB_PORT):dev Postgres (make db-up)" \
		"WA_RENDERER_PORT=$(WA_RENDERER_PORT):Vite dev server (make dev)" \
		"WA_BACKEND_DEV_PORT=$(WA_BACKEND_DEV_PORT):standalone backend (make dev-backend)" \
		"54329=54329:the app's own Postgres container"; do \
		name=$${entry%%=*}; rest=$${entry#*=}; port=$${rest%%:*}; what=$${rest#*:}; \
		owner=$$(lsof -nP -iTCP:$$port -sTCP:LISTEN 2>/dev/null | awk 'NR==2 {print $$1 " (pid " $$2 ")"}'); \
		if [ -z "$$owner" ]; then status="free"; else status="IN USE by $$owner"; fi; \
		printf "  %-20s %-6s %-40s %s\n" "$$name" "$$port" "$$what" "$$status"; \
	done
	@echo "  Change a port by setting it in .env (see .env.example)."

# ---------------------------------------------------------------- database
.PHONY: db-up db-down db-logs db-psql
db-up: ## Start local Postgres (Docker)
	docker compose up -d db
	@until docker compose exec -T db pg_isready -U work_assistant >/dev/null 2>&1; do sleep 1; done
	@docker compose exec -T db psql -U work_assistant -d postgres -tAc \
		"SELECT 1 FROM pg_database WHERE datname='work_assistant_test'" | grep -q 1 \
		|| docker compose exec -T db createdb -U work_assistant work_assistant_test
	@echo "Postgres ready on 127.0.0.1:$(WA_DB_PORT) (databases: work_assistant, work_assistant_test)"
db-down: ## Stop local Postgres (data is kept in the volume)
	docker compose down
db-logs: ## Tail Postgres logs
	docker compose logs -f db
db-psql: ## Open psql on the local database
	docker compose exec db psql -U work_assistant work_assistant

# ---------------------------------------------------------------- dev
.PHONY: dev dev-managed-db dev-backend e2e
dev: check-node check-electron ## Run the desktop app (uses the dev database: run make db-up first)
	cd $(DESKTOP) && npm run dev
dev-managed-db: check-node check-electron ## Run the desktop app with the database it manages itself in Docker (like the real app)
	cd $(DESKTOP) && WA_DATABASE_URL= npm run dev
e2e: check-node check-electron ## Build the desktop app and run the end-to-end smoke test (needs make db-up)
	cd $(DESKTOP) && npm run build && npm run e2e
dev-backend: ## Run only the backend with auto-reload
ifneq ($(HAS_BACKEND),)
	cd $(BACKEND) && uv run work-assistant-server --reload --port $(WA_BACKEND_DEV_PORT) --token dev-token
else
	@echo "backend/ not created yet (slice S0.2)"
endif

# ---------------------------------------------------------------- quality
.PHONY: lint format typecheck arch test test-unit test-integration check
lint: ## Lint backend and desktop
ifneq ($(HAS_BACKEND),)
	cd $(BACKEND) && uv run ruff check . && uv run ruff format --check .
	cd $(BACKEND) && uv run ruff check --config pyproject.toml --extend-exclude ../tools/new_module/templates ../tools && uv run ruff format --check --config pyproject.toml --extend-exclude ../tools/new_module/templates ../tools
endif
ifneq ($(HAS_DESKTOP),)
	cd $(DESKTOP) && npm run lint && npm run format:check
endif
format: ## Auto-format backend and desktop
ifneq ($(HAS_BACKEND),)
	cd $(BACKEND) && uv run ruff check --fix . && uv run ruff format .
endif
ifneq ($(HAS_DESKTOP),)
	cd $(DESKTOP) && npm run format
endif
typecheck: ## Static type checks (mypy, tsc)
ifneq ($(HAS_BACKEND),)
	cd $(BACKEND) && uv run mypy
endif
ifneq ($(HAS_DESKTOP),)
	cd $(DESKTOP) && npm run typecheck
endif
arch: ## Architecture rules (import-linter, boundaries)
ifneq ($(HAS_BACKEND),)
	cd $(BACKEND) && if [ -f .importlinter ]; then uv run lint-imports; fi
endif
test: ## All tests (start the database first: make db-up)
ifneq ($(HAS_BACKEND),)
	cd $(BACKEND) && uv run pytest
endif
ifneq ($(HAS_DESKTOP),)
	cd $(DESKTOP) && npm test
endif
test-unit: ## Backend unit tests only (no database)
ifneq ($(HAS_BACKEND),)
	cd $(BACKEND) && uv run pytest -m "not integration"
endif
test-integration: ## Backend integration tests (needs Postgres)
ifneq ($(HAS_BACKEND),)
	cd $(BACKEND) && uv run pytest -m integration
endif
check: lint typecheck arch test ## Everything CI runs — run before opening a PR

# ---------------------------------------------------------------- migrations
.PHONY: migrate migration
migrate: ## Apply all migrations to the dev database
	cd $(BACKEND) && uv run work-assistant-migrate upgrade
migration: ## New migration: make migration schema=<schema> m="<message>"
	@test -n "$(schema)" -a -n "$(m)" || (echo 'usage: make migration schema=<schema> m="<message>"'; exit 1)
	cd $(BACKEND) && uv run work-assistant-migrate upgrade && uv run work-assistant-migrate revision --schema $(schema) -m "$(m)"

# ---------------------------------------------------------------- packaging
.PHONY: backend-binary package audit
backend-binary: ## Freeze the backend into backend/dist/work-assistant-server (PyInstaller)
	cd $(BACKEND)/packaging && uv run --group build pyinstaller --noconfirm --clean \
		--distpath ../dist --workpath ../build work-assistant-server.spec
package: check-node backend-binary ## Build the desktop app for this machine (macOS: a .dmg in desktop/release/)
	cd $(DESKTOP) && npm run build && npx electron-builder --publish never
# Known vulnerabilities with no fix yet, each with why and when to remove (specs/07 SEC-NFR-09).
# CVE-2026-137940: Pillow ImageMath integer overflow (medium, local); Pillow only comes in
# through python-pptx and the app never uses ImageMath; remove once Pillow ships a fix.
AUDIT_IGNORE := --ignore-vuln CVE-2026-137940

audit: ## Check backend and desktop dependencies for known vulnerabilities
	cd $(BACKEND) && uv export -q --no-dev --no-emit-project --format requirements-txt > ../build-requirements.txt \
		&& uv run pip-audit -r ../build-requirements.txt --disable-pip --progress-spinner off \
			$(AUDIT_IGNORE); \
		status=$$?; rm -f ../build-requirements.txt; exit $$status
	cd $(DESKTOP) && npm audit --omit=dev --audit-level=high

# ---------------------------------------------------------------- codegen
.PHONY: gen-api new-module
API_DIR := $(DESKTOP)/src/shared/api
gen-api: ## Regenerate the OpenAPI schema and the TypeScript API types (commit both)
	cd $(BACKEND) && uv run work-assistant-openapi > ../$(API_DIR)/openapi.json
	cd $(DESKTOP) && npx openapi-typescript src/shared/api/openapi.json -o src/shared/api/schema.d.ts --root-types --alphabetize \
		&& npx prettier --write src/shared/api/openapi.json src/shared/api/schema.d.ts >/dev/null
new-module: ## New module (backend + desktop): make new-module name=<plural> [entity= label= icon= order= shortcut=]
	@test -n "$(name)" || { echo 'usage: make new-module name=todos [entity=todo] [label="Todos"] [icon=ListTodo] [order=2] [shortcut=2]'; exit 1; }
	cd $(BACKEND) && uv run python ../tools/new_module/generate.py $(name) \
		$(if $(entity),--entity $(entity)) $(if $(label),--label "$(label)") $(if $(icon),--icon $(icon)) \
		$(if $(order),--order $(order)) $(if $(shortcut),--shortcut $(shortcut))
