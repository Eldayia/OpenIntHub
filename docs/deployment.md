# Deployment guide

Production setup for OpenINT Hub: an existing reverse proxy terminates TLS and
reaches `openint-web` through the shared external `proxy` network. Only
`openint-web` is published (and the dev port mapping can stay off).

## Prerequisites

- Docker with Compose v2, GNU make.
- The external `proxy` network, created once (Compose never creates it;
  `make dev` does it too):

  ```sh
  docker network inspect proxy >/dev/null 2>&1 || docker network create proxy
  ```

- A reverse proxy attached to `proxy` (Nginx Proxy Manager or equivalent),
  which terminates TLS.
- A writable host directory for persistent data
  (`/srv/docker/tools/openint-hub` in the examples).

## Environment

```sh
cp .env.example .env
```

`.env` is git-ignored: never commit it, never paste its contents.

### Required

Replace every `changeme-` value before exposing the instance.

| Variable             | Notes                                                                |
| -------------------- | -------------------------------------------------------------------- |
| `OPENINT_DATA_ROOT`  | Host directory for the bind mounts; must exist and be writable.      |
| `POSTGRES_PASSWORD`  | Generate with `openssl rand -hex 16`.                                |
| `DATABASE_URL`       | Keep in sync with `POSTGRES_*`; host is `openint-db` (do not change). |
| `OPENINT_SECRET_KEY` | Session/token signing secret; `openssl rand -hex 32`.                |

### Optional (defaults shown)

| Variable                       | Default            | Notes                                                              |
| ------------------------------ | ------------------ | ------------------------------------------------------------------ |
| `TZ`                           | `Europe/Paris`     | Container timezone.                                                 |
| `OPENINT_ORIGIN`               | unset              | Public URL used to build absolute URLs; set it in production.       |
| `OPENINT_HTTP_PORT`            | `3080`             | Dev-only host port on `openint-web`; prod traffic goes via `proxy`. |
| `OPENINT_DATA_DIR`             | `/app/data`        | Seed YAML directory inside the API/worker image (`data/` is copied there at build). |
| `OPENINT_ADMIN_EMAIL`          | unset              | First-boot admin bootstrap; read only while `users` is empty.       |
| `OPENINT_ADMIN_PASSWORD`       | unset              | Idem. Alternative: the CLI `create-admin` command.                  |
| `OPENINT_CORS_ORIGINS`         | empty (disabled)   | Comma-separated origins; list the origins where the bookmarklet is used. |
| `OPENINT_BEHIND_PROXY`         | `1`                | Trust `X-Forwarded-*`; `openint-web` recomputes the headers.        |
| `OPENINT_SESSION_TTL_DAYS`     | `7`                | Session cookie lifetime.                                            |
| `OPENINT_RATE_LIMIT_ENABLED`   | `1`                | Sliding-window rate limit.                                          |
| `OPENINT_RATE_LIMIT_RPM`       | `300`              | Requests per minute per client.                                     |
| `OPENINT_VERIFY_*`             | see `.env.example` | Fetcher tunables: allowed ports `[80,443]`, user agent, per-domain interval (2 s), daily budget (2000), timeouts, body caps. |
| `OPENINT_SCHED_*`              | see `.env.example` | Worker crontabs (UTC) and tick cadence (60 s).                      |
| `OPENINT_HERMES_WRITE_ENABLED` | `1`                | Hermes write-through to the database.                               |
| `OPENINT_{DB,API,WORKER,WEB}_{CPUS,MEMORY}` | see below | Compose resource limits.                                         |

The commented block in `.env.example` lists the built-in defaults audited
against the settings classes: it can stay commented. Compose passes a fixed
set of variables through its `x-backend-env` anchor; add any other variable to
that anchor in `compose.yaml` to activate it.

## Reverse proxy

The proxy reaches the web server as plain HTTP on the `proxy` network; no
websockets are needed; TLS is terminated at the proxy.

- Upstream: `openint-web:3000` (container-to-container, so the service name).
- With Nginx Proxy Manager: add a proxy host, scheme `http`, forward host
  `openint-web`, forward port `3000`, no websocket support required.
- With plain nginx:

  ```nginx
  location / {
      proxy_pass http://openint-web:3000;
      proxy_set_header Host $host;
      proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
      proxy_set_header X-Forwarded-Proto $scheme;
  }
  ```

Then set `OPENINT_ORIGIN=https://openint.example.com` (your public URL).
`OPENINT_BEHIND_PROXY=1` (the default) makes audit logs and rate limiting see
real client IPs. Web and MCP (`/api/*`, `/mcp`) share the one public origin.

## Web service and proxying

`openint-web` does not run SvelteKit's default entry point: it runs
`frontend/server.mjs`, a plain Node HTTP server (standard library only) in
front of the adapter-node build. Requests to `/api` and `/mcp` (with any
sub-path) are forwarded to the API (`API_URL` in `compose.yaml`); everything
else is handed to SvelteKit unchanged. No SvelteKit configuration is needed:
SvelteKit 3's built-in CSRF gate cannot be disabled, and it rejected the
bodiless `DELETE /mcp` that MCP clients send to end a session (403). Through
the proxy, that request never reaches SvelteKit and the backend answers 200.
The backend keeps its own CSRF protection on cookie-authenticated mutations;
the proxy adds nothing to it.

The dev server (`npm run dev`) does not go through `server.mjs`: requests
reach the SvelteKit hook (`src/hooks.server.ts`), which still proxies the
server-side `event.fetch('/api/...')` calls, so a bodiless `DELETE /mcp`
answers 403 in dev and 200 in the built image.

## Data on the host

The only bind mount is the PostgreSQL data directory:

```
${OPENINT_DATA_ROOT}/postgres -> /var/lib/postgresql/data
```

With the default root: `/srv/docker/tools/openint-hub/postgres`. Create the
root before the first start:

```sh
sudo mkdir -p /srv/docker/tools/openint-hub
```

Everything else lives in named volumes or images; wiping the bind mount wipes
the catalog, users and evidence bookkeeping.

## Resource limits

Applied through `deploy.resources.limits`, tunable via `.env`.

| Service          | CPU  | Memory limit | Measured idle     |
| ---------------- | ---- | ------------ | ----------------- |
| `openint-db`     | 1.0  | 1g           | ~90 MiB           |
| `openint-api`    | 0.5  | 512M         | ~120 MiB (peaks ~170 MiB on Argon2id login) |
| `openint-worker` | 0.5  | 256M         | ~77 MiB           |
| `openint-web`    | 0.5  | 256M         | ~28 MiB           |

The limits leave comfortable headroom: the API spikes during password checks
(Argon2id), everything else idles low.

## Backups

`docker/backup.sh` and `docker/restore.sh` exist as **stubs** (not implemented
yet). Until they are real, back up with `pg_dump` directly:

```sh
mkdir -p backups
docker compose exec openint-db pg_dump -U openint openint \
    | gzip > backups/openint-$(date -u +%Y%m%dT%H%M%SZ).sql.gz
```

Restore (API and worker stopped):

```sh
docker compose stop openint-api openint-worker
gunzip -c backups/<dump>.sql.gz \
    | docker compose exec -T openint-db psql -U openint openint
docker compose start openint-api openint-worker
```

## Upgrades

```sh
git pull
make dev
```

`make dev` rebuilds the images, applies the Alembic migrations and restarts
the stack. Database data is kept (see the bind mount above); check the
repository notes for manual steps between releases.
