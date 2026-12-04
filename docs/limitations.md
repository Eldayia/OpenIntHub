# Known limitations

Accepted tradeoffs for a single-admin, self-hosted instance. Review this page
before exposing the instance to anything beyond your own network.

## Sessions and authentication

- **Stateless sessions.** Session cookies are signed, not stored server-side,
  so a stolen cookie stays valid until its TTL expires (7 days by default,
  `OPENINT_SESSION_TTL_DAYS`). Changing the password or the TOTP settings
  invalidates existing sessions (they carry a `password_version`), but there
  is no server-side session revocation list.
- **TOTP secrets are stored plaintext at rest**, and there is no replay
  cache: within the ~90 s validity window of a code, the same code can be
  accepted twice. The database is internal-only and the threat model is a
  single admin, but a database dump would expose the secrets.

## Web security

- **No strict CSP header.** Svelte auto-escapes output and the codebase uses
  no `{@html}`, so the XSS surface is small, but a Content-Security-Policy is
  not set as defense-in-depth. Add one at the reverse proxy if you want it.

## Hermes submissions

- **Approving a non-source submission creates a bogus source.** Hermes
  reports several kinds (`update`, `category`, `note`, `broken`, `evidence`);
  approving any of those through the REST approve endpoint materializes a
  source that should not exist. Inspect submission payloads before approving.
  A dedicated review flow for non-source kinds is future work.

## Miscellaneous

- **Last-admin protection has a count-then-update race**: two concurrent
  demotions could both pass the "at least one admin remains" check.
  Negligible with a single admin; noted for completeness.
- **MCP batch errors echo sanitized SQLAlchemy text**: batch operations
  surface database error messages with parameters redacted. They are
  sanitized but still somewhat verbose for an AI agent.
- **The bookmarklet token lives in cleartext in the bookmark** of every
  browser that uses it, and `OPENINT_CORS_ORIGINS` must list the origins of
  the pages submitting suggestions. Treat the token as a low-privilege
  credential: it can only create suggestions.
- **Docker base images are pinned by tag, not digest**, so an upstream tag
  re-push could change image contents between rebuilds.

## Test counts at initial release

- Backend: 246 pytest tests
- Frontend: 60 vitest tests
- CLI: 83 pytest tests
