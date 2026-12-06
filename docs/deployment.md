# Deployment guide

Production deployment for OpenINT Hub runs prebuilt images from GHCR: nothing
is built on the server. CI publishes two images on every push to `main`, only
when all test jobs pass: `ghcr.io/eldayia/openint-hub-api` and
`ghcr.io/eldayia/openint-hub-web`, tagged `latest` and `sha-<7-char commit>`,
for `linux/amd64` and `linux/arm64`. An existing reverse proxy terminates TLS
and reaches `openint-web` through the shared external `proxy` network; the
production compose file publishes no host port.

## Deploy on a server (prebuilt images)

### Prerequisites

- A server with Docker and Compose v2 (GNU make is not needed).
- A writable host directory for persistent data
  (`/srv/docker/tools/openint-hub` in the examples):

  ```sh
  sudo mkdir -p /srv/docker/tools/openint-hub
  ```

- A reverse proxy attached to the external `proxy` network (Nginx Proxy
  Manager in the examples), which terminates TLS.
- CI-pushed images: every push to `main` that passes all test jobs refreshes
  the `latest` and `sha-<commit>` tags of both images.

### Get the files

Only two files are needed on the server: `compose.prod.yaml` and your `.env`.
Download them (or clone the repository):

```sh
curl -fsSLO https://raw.githubusercontent.com/Eldayia/OpenIntHub/main/compose.prod.yaml
curl -fsSLO https://raw.githubusercontent.com/Eldayia/OpenIntHub/main/.env.example
cp .env.example .env
```

The optional smoke-test override is `compose.prod.access.yaml`; grab it too if
you want the loopback test below before the reverse proxy is ready.

### Fill .env

Set at least the required variables. `.env` is git-ignored: never commit it,
never paste its contents.

Required (the production file refuses to start without them):

| Variable             | Notes                                                                  |
| -------------------- | ---------------------------------------------------------------------- |
| `OPENINT_DATA_ROOT`  | Host directory for the bind mounts; must exist and be writable.        |
| `POSTGRES_PASSWORD`  | Generate with `openssl rand -hex 16`.                                  |
| `DATABASE_URL`       | Keep in sync with `POSTGRES_*`; host is `openint-db` (do not change).  |
| `OPENINT_SECRET_KEY` | Session/token signing secret; `openssl rand -hex 32`.                  |
| `OPENINT_ORIGIN`     | Public URL of the app (`https://openint.example.com`).                 |

Useful optional variables:

| Variable                            | Default        | Notes                                                            |
| ----------------------------------- | -------------- | ---------------------------------------------------------------- |
| `OPENINT_IMAGE_TAG`                 | `latest`       | Image tag to run; pin `sha-<commit>` for a known release.         |
| `OPENINT_ADMIN_EMAIL`               | unset          | First-boot admin bootstrap; read only while `users` is empty.     |
| `OPENINT_ADMIN_PASSWORD`            | unset          | Idem. Alternative: the CLI `create-admin` command.                |
| `OPENINT_CORS_ORIGINS`              | empty (off)    | Origins where the browser-extension bookmarklet is used.          |
| `OPENINT_HTTP_PORT`                 | `3080`         | Loopback port of the smoke-test override only; never public.      |
| `TZ`                                | `Europe/Paris` | Container timezone.                                               |

The full list of tunables lives in [Environment](#environment) below and in
`.env.example`.

### Create the proxy network

The `proxy` network is external: Compose never creates it. Create it once if
missing:

```sh
docker network inspect proxy >/dev/null 2>&1 || docker network create proxy
```

Your Nginx Proxy Manager container must be attached to that same `proxy`
network, or it cannot resolve `openint-web`.

### Pull the images

```sh
docker compose -f compose.prod.yaml pull
```

The images are public: the repository is public and its packages inherit that
visibility, so the pull works without logging in. If the pull is denied, the
package visibility was changed on GitHub: either set it back to public
(GitHub, Packages, the package, Package settings, Change visibility) or log in
on the server with `docker login ghcr.io` using a classic personal access
token carrying `read:packages` (a fine-grained token does not work for GHCR).

### Start

```sh
docker compose -f compose.prod.yaml up -d
```

On first start:

1. `openint-migrate` runs `alembic upgrade head` once, after the database is
   healthy. The API and the worker wait for it to complete successfully
   (`service_completed_successfully`) before starting.
2. If `OPENINT_ADMIN_EMAIL` and `OPENINT_ADMIN_PASSWORD` are set, the first
   administrator is created (read only while the users table is empty).
   Otherwise create one afterwards; the password is prompted, kept out of the
   shell history:

   ```sh
   docker compose -f compose.prod.yaml exec openint-api \
       python -m app.services.users create-admin --email admin@example.com
   ```

### Optional: seed the catalog

The seed is a one-shot service behind the `tools` profile, idempotent
(upsert; prints created / updated / skipped counts):

```sh
docker compose -f compose.prod.yaml --profile tools run --rm openint-seed
```

### Optional: loopback smoke test

Before Nginx Proxy Manager is configured, publish the web port on loopback
only with the override file:

```sh
docker compose -f compose.prod.yaml -f compose.prod.access.yaml up -d
curl -fsS http://127.0.0.1:3080/api/v1/health
```

`OPENINT_HTTP_PORT` (default `3080`) tunes the port; the mapping is bound to
`127.0.0.1` and never exposes the app publicly. When done, recreate the stack
without the override:

```sh
docker compose -f compose.prod.yaml up -d
```

### Nginx Proxy Manager

Add a proxy host for your domain:

- Scheme `http`, forward host `openint-web`, forward port `3000`
  (container-to-container through `proxy`).
- Enable TLS as usual (Let's Encrypt certificate).
- No websocket support needed, no custom nginx config.

Then make sure `OPENINT_ORIGIN` matches the public URL; web and MCP
(`/api/*`, `/mcp`) share the one public origin.

### Upgrade

Every new push to `main` that passes all tests refreshes the images. To
upgrade:

```sh
docker compose -f compose.prod.yaml pull
docker compose -f compose.prod.yaml up -d
```

`openint-migrate` applies new Alembic migrations before the API and the
worker restart; database data is kept (see the bind mount below).

### Rollback (pin a tag)

Set `OPENINT_IMAGE_TAG` in `.env` to a known release (for example
`OPENINT_IMAGE_TAG=sha-abc1234`), then run `pull` and `up -d` again. Note:
rolling back the image does not undo SQL migrations that already ran.

### Backup and restore

`docker/backup.sh` and `docker/restore.sh` in the repository are **stubs**
(not implemented yet). Until they are real, back up with `pg_dump` through
the container:

```sh
mkdir -p backups
docker compose -f compose.prod.yaml exec -T openint-db \
    sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
    | gzip > backups/openint-$(date -u +%Y%m%dT%H%M%SZ).sql.gz
```

Restore (API and worker stopped):

```sh
docker compose -f compose.prod.yaml stop openint-api openint-worker
gunzip -c backups/<dump>.sql.gz \
    | docker compose -f compose.prod.yaml exec -T openint-db \
          sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB"'
docker compose -f compose.prod.yaml start openint-api openint-worker
```

### Logs and troubleshooting

```sh
docker compose -f compose.prod.yaml ps
docker compose -f compose.prod.yaml logs -f --tail=200
docker compose -f compose.prod.yaml logs openint-migrate
```

- `openint-api` and `openint-worker` stay down: check `openint-migrate`
  first. A crashed migration blocks them by design
  (`service_completed_successfully`); fix the cause and run `up -d` again.
- `network proxy declared as external, but could not be found`: create the
  network (see above).
- Nginx Proxy Manager answers 502: NPM is not attached to the `proxy`
  network.

## Environment

```sh
cp .env.example .env
```

`.env` is git-ignored: never commit it, never paste its contents. Replace
every `changeme-` value before exposing the instance.

### Required in production

| Variable             | Notes                                                                  |
| -------------------- | ---------------------------------------------------------------------- |
| `OPENINT_DATA_ROOT`  | Host directory for the bind mounts; must exist and be writable.        |
| `POSTGRES_PASSWORD`  | Generate with `openssl rand -hex 16`.                                  |
| `DATABASE_URL`       | Keep in sync with `POSTGRES_*`; host is `openint-db` (do not change).  |
| `OPENINT_SECRET_KEY` | Session/token signing secret; `openssl rand -hex 32`.                  |
| `OPENINT_ORIGIN`     | Public URL used to build absolute URLs; required by `compose.prod.yaml`. |

### Optional (defaults shown)

| Variable                       | Default            | Notes                                                              |
| ------------------------------ | ------------------ | ------------------------------------------------------------------ |
| `OPENINT_IMAGE_TAG`            | `latest`           | GHCR tag to run (`latest` or `sha-<commit>`).                       |
| `TZ`                           | `Europe/Paris`     | Container timezone.                                                 |
| `OPENINT_HTTP_PORT`            | `3080`             | Dev host port (`compose.yaml`) and loopback smoke test (`compose.prod.access.yaml`); never public in production. |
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
that anchor in `compose.yaml` and `compose.prod.yaml` to activate it.

## Reverse proxy

The proxy reaches the web server as plain HTTP on the `proxy` network; no
websockets are needed; TLS is terminated at the proxy. With Nginx Proxy
Manager, see the step in the deployment procedure above. With plain nginx:

```nginx
location / {
    proxy_pass http://openint-web:3000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

`OPENINT_ORIGIN` must be your public URL, and `OPENINT_BEHIND_PROXY=1` (the
default) makes audit logs and rate limiting see real client IPs. Web and MCP
(`/api/*`, `/mcp`) share the one public origin.

## Web service and proxying

`openint-web` does not run SvelteKit's default entry point: it runs
`frontend/server.mjs`, a plain Node HTTP server (standard library only) in
front of the adapter-node build. Requests to `/api` and `/mcp` (with any
sub-path) are forwarded to the API (`API_URL` in the compose files);
everything else is handed to SvelteKit unchanged. No SvelteKit configuration
is needed: SvelteKit 3's built-in CSRF gate cannot be disabled, and it
rejected the bodiless `DELETE /mcp` that MCP clients send to end a session
(403). Through the proxy, that request never reaches SvelteKit and the
backend answers 200. The backend keeps its own CSRF protection on
cookie-authenticated mutations; the proxy adds nothing to it.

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

Applied through `deploy.resources.limits`, tunable via `.env` and identical
in `compose.yaml` and `compose.prod.yaml`.

| Service          | CPU  | Memory limit | Measured idle     |
| ---------------- | ---- | ------------ | ----------------- |
| `openint-db`     | 1.0  | 1g           | ~90 MiB           |
| `openint-api`    | 0.5  | 512M         | ~120 MiB (peaks ~170 MiB on Argon2id login) |
| `openint-worker` | 0.5  | 256M         | ~77 MiB           |
| `openint-web`    | 0.5  | 256M         | ~28 MiB           |

The limits leave comfortable headroom: the API spikes during password checks
(Argon2id), everything else idles low.

## Local development

On a dev machine, use `compose.yaml` (images are built locally) through the
Makefile. Requirements: Docker with Compose v2, GNU make.

```sh
make dev
```

`make dev` copies `.env.example` to `.env` if missing, creates the external
`proxy` network if missing, builds the images, starts the database, applies
the migrations (`make migrate`) and starts the stack. Then:

- Web UI: <http://localhost:3080> (dev-only port, `OPENINT_HTTP_PORT`)
- API health: `docker compose exec openint-api curl -sf http://localhost:8000/api/v1/health`
- Seed the catalog: `make seed`

Other targets: `make up` (start without rebuilding), `make down`, `make
logs`, `make ps`, `make build`, `make migrate`, `make seed`, `make test`,
`make lint`. The first admin is created the same way as in production (env
bootstrap or the `create-admin` CLI).
