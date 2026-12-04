# AGENTS.md

Guidance for AI coding agents working in this repository. Placeholder: extend
it as the project grows.

## What this is

OpenINT Hub: a self-hosted OSINT resource catalog (alternative to
osintframework.com), single-admin private web app. Stack: SvelteKit 3 +
Svelte 5 + Tailwind CSS 4 frontend, FastAPI + SQLAlchemy 2 backend,
PostgreSQL 16, a verification worker, a Typer CLI. Everything runs through
Docker Compose.

## Layout

- `backend/`: FastAPI app (`app/main.py`), worker (`app/workers/`), tests.
  Python 3.13, uv, ruff, mypy, pytest.
- `frontend/`: SvelteKit app, adapter-node, TypeScript strict.
- `cli/`: `openint` Typer CLI (placeholder).
- `data/`: categories, sources, workflows and schemas (YAML).
- `compose.yaml`: db, api, worker, web. Build contexts are the repo root.

## Commands

- `make dev`: create `.env` and the `proxy` network if missing, build, start.
- `make test`: backend pytest + frontend svelte-check.
- `make lint`: ruff + svelte-check.
- `docker compose config -q` validates the compose file (needs a `.env`).

## Rules

- Do not create the external `proxy` network in Compose; only the Makefile's
  dev target creates it.
- Never publish host ports other than the dev-only `OPENINT_HTTP_PORT` on
  `openint-web`. Only `openint-worker` may sit on `openint-egress`.
- Never touch `.env` or secrets; edit `.env.example` only.
- ASCII only. Match the style of the surrounding code. Run `make lint` and
  `make test` before handing over.
- OSINT captures and evidence stay out of git (see `.gitignore`).
