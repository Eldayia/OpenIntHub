# OpenINT Hub - development helpers (POSIX sh, docker compose v2+).
# Run `make` or `make help` to list the targets.

COMPOSE ?= docker compose

.DEFAULT_GOAL := help
.PHONY: help dev up down logs ps build config migrate seed deps lint test env network

help: ## Show this help
	@printf 'OpenINT Hub - targets:\n\n'
	@awk 'BEGIN { FS = ":.*##" } /^[a-zA-Z_-]+:.*##/ { printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

env: ## Create .env from .env.example if missing (edit the changeme- values)
	@if [ ! -f .env ]; then \
		cp .env.example .env; \
		echo ">> created .env from .env.example: CHANGE the 'changeme-' values before exposing this instance"; \
	fi

network: ## Create the external 'proxy' network if missing (dev convenience)
	@docker network inspect proxy >/dev/null 2>&1 || docker network create proxy

dev: env network ## Build, migrate and start the stack (dev: creates .env and the proxy network if missing)
	$(COMPOSE) build
	$(COMPOSE) up -d --wait openint-db
	$(MAKE) migrate
	$(COMPOSE) up -d

migrate: env ## Apply the database migrations (needs the db up; the api crashes until the schema exists)
	$(COMPOSE) run --rm --no-deps openint-api alembic upgrade head

seed: env ## Seed the catalog from the YAML data (needs a migrated database)
	$(COMPOSE) exec openint-api python -m app.services.seeding

up: ## Start the stack without rebuilding (needs .env and the proxy network)
	$(COMPOSE) up -d

down: ## Stop and remove the containers (keeps volumes and data)
	$(COMPOSE) down

logs: ## Follow the logs of all services
	$(COMPOSE) logs -f --tail=200

ps: ## List the services and their state
	$(COMPOSE) ps

build: env ## Build all images
	$(COMPOSE) build

config: env ## Validate and print the resolved compose configuration
	$(COMPOSE) config

deps: ## Install the local toolchain (frontend npm ci, backend uv sync)
	cd frontend && npm ci
	cd backend && uv sync --extra dev

lint: ## Run ruff (backend) and svelte-check (frontend)
	cd backend && uv run --extra dev -- ruff check .
	cd frontend && npm run check --if-present

test: ## Run backend tests (pytest via uv) and frontend checks
	cd backend && uv run --extra dev -- pytest -q
	cd frontend && npm run check --if-present
