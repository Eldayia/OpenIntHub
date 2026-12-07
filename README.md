# OpenINT Hub

Self-hosted OSINT resource catalog (an alternative to osintframework.com).
Single-admin private web app: curate sources, categories and workflows, and keep
them verified. Sources can be created and edited from the web interface
(`/sources/nouveau` and the edit form on a source page), including their
categories, tags and statuses.

> **Status: usable.** Single-admin instance with a seeded catalog, MCP server,
> browser extension and CLI. See [Documentation](#documentation) for the
> deployment guide and the known limitations.

## Stack

| Layer    | Technology                                                         |
| -------- | ------------------------------------------------------------------ |
| Frontend | SvelteKit 3 (Svelte 5, TypeScript, Tailwind CSS 4), adapter-node    |
| API      | Python 3.13, FastAPI, SQLAlchemy 2, Alembic, pydantic               |
| MCP      | FastMCP server on the same origin (`/mcp`), 18 tools for AI agents |
| Worker   | Python 3.13 (source verification scheduler + job loop)              |
| Database | PostgreSQL 16                                                      |
| CLI      | Python 3.13, Typer (`openint`)                                     |
| Infra    | Docker Compose, behind an existing reverse proxy on `proxy` network |

In production the web service does not run SvelteKit's default entry point:
`frontend/server.mjs`, a plain Node HTTP server, sits in front of the
adapter-node build and proxies `/api` and `/mcp` to the API before handing
everything else to SvelteKit.

## Quickstart

On a server, deploy the prebuilt images published by CI instead of building
locally: the procedure (based on `compose.prod.yaml` and a filled `.env`)
lives in the [deployment guide](docs/deployment.md). The quickstart below is
the local development flow with `compose.yaml`, where images are built on
your machine.

Requirements: Docker with Compose v2, GNU make.

```sh
make dev
```

`make dev` copies `.env.example` to `.env` if missing, creates the external
`proxy` network if missing, builds the images, starts the database, applies
the migrations (`make migrate`) and starts the stack. Then:

- Web UI: <http://localhost:3080> (dev-only port, `OPENINT_HTTP_PORT`)
- API health: `docker compose exec openint-api curl -sf http://localhost:8000/api/v1/health`

**Before exposing the instance**, edit `.env`:

- replace every `changeme-` value (`openssl rand -hex 16` for the database
  password, `openssl rand -hex 32` for `OPENINT_SECRET_KEY`),
- set `OPENINT_ORIGIN` to the public URL used in the browser,
- point `OPENINT_DATA_ROOT` to a writable directory on the host.

### First run

Create the administrator account. Either run the CLI inside the API
container after `make dev` (the password is prompted, kept out of the shell
history; `--password` passes it inline):

```sh
docker compose exec openint-api python -m app.services.users create-admin --email admin@example.com
```

Or set `OPENINT_ADMIN_EMAIL` and `OPENINT_ADMIN_PASSWORD` in `.env` before
the first start: they are read only while the users table is empty.

Then seed the catalog from the YAML under `data/` (idempotent upsert; prints
created / updated / skipped counts; currently 139 categories, 145 sources
and 7 workflows):

```sh
make seed
```

## Services and networks

| Service          | Networks                                       | Published on the host                  |
| ---------------- | ---------------------------------------------- | -------------------------------------- |
| `openint-db`     | `openint-back` (internal)                      | none                                   |
| `openint-api`    | `openint-front`, `openint-back` (internal)     | none                                   |
| `openint-worker` | `openint-back` (internal), `openint-egress`    | none                                   |
| `openint-web`    | `proxy` (external), `openint-front`            | `${OPENINT_HTTP_PORT:-3080}` -> `3000` (dev only) |

- The `proxy` network is **external**: Compose never creates it. On a dev
  machine, create it once (or use `make dev`):

  ```sh
  docker network inspect proxy >/dev/null 2>&1 || docker network create proxy
  ```

- Only `openint-web` is attached to `proxy`. The reverse proxy (e.g. Nginx
  Proxy Manager) uses `openint-web:3000` as upstream: the dev port mapping is
  dev-only, and `compose.prod.yaml` publishes no host port at all.
- Only `openint-worker` can reach the internet (`openint-egress`), for source
  verification checks. The API and the database are internal-only.

## Common commands

| Command          | Action                                                     |
| ---------------- | ---------------------------------------------------------- |
| `make dev`       | Ensure `.env` and the `proxy` network, build, migrate, start |
| `make up`        | Start without rebuilding (needs `.env` and `proxy`)         |
| `make down`      | Stop and remove containers (data is kept)                   |
| `make logs`      | Follow logs                                                 |
| `make ps`        | List services                                               |
| `make build`     | Build images                                                |
| `make migrate`   | Apply the database migrations (needs the db up)             |
| `make seed`      | Seed the catalog from `data/` YAML (needs a migrated db)    |
| `make test`      | Backend pytest and frontend svelte-check (local uv + npm)   |
| `make lint`      | Backend ruff and frontend svelte-check (local uv + npm)     |
| `make help`      | All targets                                                 |

## MCP server

The API serves an MCP server (18 tools) at `/mcp` on the same origin as the
web app: the web container proxies `/api/*` and `/mcp` to the backend
(`frontend/server.mjs` forwards them before SvelteKit runs), so one public
URL and one API token cover both. Authentication is the same
`Authorization: Bearer <token>` header as the REST API. See
[integrations/hermes/README.md](integrations/hermes/README.md) for the Hermes
Agent setup (MCP config, skills, cron jobs) and the tool list.

## Repository layout

```
backend/            FastAPI app, verification worker, FastMCP server on /mcp, pytest
frontend/           SvelteKit app (Svelte 5, Tailwind CSS 4)
cli/                openint CLI (Typer)
docker/             backup / restore helpers (stubs)
data/               categories, sources, workflows, schemas (YAML)
integrations/       Hermes skills, cron jobs and config; Discord and Obsidian guides
browser-extension/  Firefox and Chromium extension + bookmarklet (send a page as a suggestion)
docs/               deployment guide and known limitations
scripts/            operational scripts (later)
compose.yaml        PostgreSQL + API + worker + web (dev: images built locally)
compose.prod.yaml   Production: same stack from prebuilt GHCR images
```

## Documentation

- [Deployment guide](docs/deployment.md): server deployment with prebuilt
  GHCR images (`compose.prod.yaml`), reverse proxy, backups and upgrades
- [Known limitations](docs/limitations.md): accepted tradeoffs and security
  notes
- [Hermes integration](integrations/hermes/README.md): MCP config, skills and
  cron jobs for AI agents
- [Browser extension](browser-extension/README.md): Firefox and Chromium
  extension + bookmarklet
- [CLI](cli/README.md): the `openint` command-line tool

## License

MIT, see [LICENSE](LICENSE).
