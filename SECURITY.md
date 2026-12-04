# Security policy

OpenINT Hub is a private, self-hosted application meant for a single
administrator. This page is a placeholder: the full policy comes later.

## Reporting a vulnerability

Do not open a public issue for security problems. Contact the maintainer
privately (see the repository profile) with a description, the affected version
and reproduction steps. You will get an answer within a few days.

## Baseline

- Only `openint-web` is exposed (through the reverse proxy). The API, the
  worker and the database have no published port; only the worker can reach
  the internet.
- Never commit `.env`, keys or captured data. `.env.example` only contains
  `changeme-` placeholders that must be replaced before deploying.
- Keep images and dependencies updated; CI builds and tests on every change.
