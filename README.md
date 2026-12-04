# OpenINT Hub

Self-hosted OSINT resource catalog (an alternative to osintframework.com).
Single-admin private web app: curate sources, categories and workflows, and keep
them verified.

> **Status: early scaffold.** Nothing is usable yet. This repository only boots
> an empty stack; full documentation comes later in `docs/`.

## Stack

| Layer    | Technology                                                         |
| -------- | ------------------------------------------------------------------ |
| Frontend | SvelteKit 2 (Svelte 5, TypeScript, Tailwind CSS 4), adapter-node    |
| API      | Python 3.13, FastAPI, SQLAlchemy 2, Alembic, pydantic               |
| Worker   | Python 3.13 (source verification jobs; placeholder)                 |
| Database | PostgreSQL 16                                                      |
| CLI      | Python 3.13, Typer (placeholder)                                   |
| Infra    | Docker Compose, behind an existing reverse proxy on `proxy` network |

## Quickstart

Requirements: Docker with Compose v2, GNU make.

```sh
make dev
```

`make dev` copies `.env.example` to `.env` if missing, creates the external
`proxy` network if missing, builds the images and starts the stack. Then:

- Web UI: <http://localhost:3080> (dev-only port, `OPENINT_HTTP_PORT`)
- API health: `docker compose exec openint-api curl -sf http://localhost:8000/api/v1/health`

**Before exposing the instance**, edit `.env`:

- replace every `changeme-` value (`openssl rand -hex 16` for the database
  password, `openssl rand -hex 32` for `OPENINT_SECRET_KEY`),
- set `OPENINT_ORIGIN` to the public URL used in the browser,
- point `OPENINT_DATA_ROOT` to a writable directory on the host.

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

- Only `openint-web` is attached to `proxy`. In production the reverse proxy
  (e.g. Nginx Proxy Manager) uses `openint-web:3000` as upstream, and the
  dev port mapping can be removed.
- Only `openint-worker` can reach the internet (`openint-egress`), for source
  verification checks. The API and the database are internal-only.

## Common commands

| Command      | Action                                                    |
| ------------ | --------------------------------------------------------- |
| `make dev`   | Ensure `.env` and the `proxy` network, build and start    |
| `make up`    | Start without rebuilding (needs `.env` and `proxy`)       |
| `make down`  | Stop and remove containers (data is kept)                 |
| `make logs`  | Follow logs                                               |
| `make ps`    | List services                                             |
| `make build` | Build images                                              |
| `make test`  | Backend pytest and frontend svelte-check (local uv + npm) |
| `make help`  | All targets                                               |

## Repository layout

```
backend/            FastAPI app, worker, tests (Python 3.13, uv)
frontend/           SvelteKit app (Svelte 5, Tailwind CSS 4)
cli/                openint CLI (Typer, placeholder)
docker/             backup / restore helpers (stubs)
data/               categories, sources, workflows, schemas (YAML)
integrations/       Hermes, Discord, Obsidian (placeholders)
browser-extension/  placeholder
docs/               full documentation (later)
scripts/            operational scripts (later)
compose.yaml        PostgreSQL + API + worker + web
```

## License

MIT, see [LICENSE](LICENSE).
