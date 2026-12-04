# Contributing

Placeholder: the full guide comes later. Until then:

## Development setup

```sh
make dev      # .env + proxy network + build + start
make test     # backend pytest, frontend svelte-check
make lint     # ruff, svelte-check
```

Local toolchains: Python 3.13+ with [uv](https://docs.astral.sh/uv/), Node 22+
with npm. Run `make deps` to install the local dependencies.

## Ground rules

- Keep the diff minimal and follow the existing style of the file you touch.
- Backend: `ruff check .` and `pytest` must pass (run from `backend/`).
- Frontend: `npm run check` and `npm run build` must pass (run from `frontend/`).
- Everything stays ASCII; commit messages follow the existing history.
- Never commit secrets or `.env`: only `.env.example` carries `changeme-`
  placeholders.
- Open an issue before large changes to the data model or the network layout.

## Pull requests

CI runs the backend, frontend and Docker builds. Keep the changelog's
`Unreleased` section up to date.
