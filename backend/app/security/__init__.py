"""Authentication and authorization primitives.

- ``passwords``: Argon2id hashing.
- ``totp``: two-factor codes (pyotp).
- ``sessions`` / ``csrf``: signed session cookie and double-submit CSRF token.
- ``tokens``: API tokens (``oit_<prefix>_<secret>``) and scopes.
- ``ratelimit``: in-memory sliding-window limiter.
- ``audit``: audit trail rows.
- ``config``: security settings (``OPENINT_*``).
- ``deps``: FastAPI dependencies (current user, scopes, admin).
"""
