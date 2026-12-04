"""Authentication and authorization: startup checks, first-admin bootstrap,
login and lockout, CSRF, sessions, TOTP, API tokens and their scopes."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pyotp
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.models import ApiToken, AuditLog, User
from app.security.csrf import CSRF_COOKIE
from app.security.passwords import hash_password
from app.security.sessions import SESSION_COOKIE, issue_session
from app.services.users import ensure_first_admin
from app.services.users import main as users_cli
from tests.conftest import (
    ADMIN_EMAIL,
    ADMIN_PASSWORD,
    API,
    admin_session,
    bearer_session,
    create_app,
    csrf_headers,
    login,
    mint_token,
    replace_cookie,
)

LOGIN = f"{API}/auth/login"
ME = f"{API}/auth/me"
SOURCES = f"{API}/sources"
NEW_PASSWORD = "NewPass123!"


def user_count(engine: Engine) -> int:
    with Session(engine) as session:
        return int(session.scalar(select(func.count()).select_from(User)) or 0)


def audit_ips(engine: Engine, action: str) -> list[str | None]:
    with Session(engine) as session:
        rows = session.scalars(select(AuditLog).where(AuditLog.action == action)).all()
        return [row.ip for row in rows]


def valid_code(secret: str) -> str:
    return str(pyotp.TOTP(secret).now())


def invalid_code(secret: str) -> str:
    """A six-digit code that is not valid for ``secret`` (window +/- 1)."""
    totp = pyotp.TOTP(secret)
    for index in range(300_000):
        code = f"{index:06d}"
        if not totp.verify(code, valid_window=1):
            return code
    raise AssertionError("unreachable")


def enable_totp(client: TestClient) -> str:
    response = client.post(f"{API}/auth/totp/setup", headers=csrf_headers(client))
    assert response.status_code == 200, response.text
    secret = str(response.json()["secret"])
    confirmed = client.post(
        f"{API}/auth/totp/confirm", json={"code": valid_code(secret)}, headers=csrf_headers(client)
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["totp_enabled"] is True
    return secret


# --------------------------------------------------------------------------
# Startup and first-admin bootstrap
# --------------------------------------------------------------------------


def test_app_refuses_to_start_without_a_secret_key(clean_db: None, set_env: Any) -> None:
    set_env(OPENINT_SECRET_KEY=None)
    with pytest.raises(RuntimeError, match="OPENINT_SECRET_KEY"), TestClient(create_app()):
        pass  # pragma: no cover


def test_insecure_dev_secret_only_allows_startup_outside_production(
    clean_db: None, set_env: Any
) -> None:
    set_env(OPENINT_SECRET_KEY=None, OPENINT_ALLOW_INSECURE_DEV_SECRET="1")
    with TestClient(create_app()) as client:
        assert client.get(f"{API}/health").status_code == 200
    set_env(OPENINT_ENVIRONMENT="production")
    with pytest.raises(RuntimeError, match="OPENINT_SECRET_KEY"), TestClient(create_app()):
        pass  # pragma: no cover


def test_health_checks_the_database(clean_db: None, set_env: Any) -> None:
    with TestClient(create_app()) as client:
        response = client.get(f"{API}/health")
    assert response.status_code == 200
    assert set(response.json()) == {"status", "version"}

    # Unreachable database: the probe fails with 503 (no lifespan: startup
    # would stop on the same error).
    set_env(DATABASE_URL="postgresql+psycopg://openint:openint@127.0.0.1:1/openint")
    client = TestClient(create_app())
    response = client.get(f"{API}/health")
    assert response.status_code == 503
    assert response.json()["code"] == "database_unavailable"


def test_bootstrap_creates_the_first_admin_once(clean_db: None, engine: Engine) -> None:
    with admin_session() as client:
        me = client.get(ME).json()
    assert me["email"] == ADMIN_EMAIL
    assert me["is_admin"] is True
    assert user_count(engine) == 1

    with TestClient(create_app()):
        pass  # a restart never creates a second account
    assert user_count(engine) == 1


def test_bootstrap_without_environment_logs_a_warning(
    clean_db: None, set_env: Any, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    set_env(OPENINT_ADMIN_EMAIL=None, OPENINT_ADMIN_PASSWORD=None)
    caplog.set_level(logging.WARNING, logger="openint.users")
    with TestClient(create_app()):
        pass
    assert user_count(engine) == 0
    assert "OPENINT_ADMIN_EMAIL" in caplog.text


def test_ensure_first_admin_service(
    db: Session, set_env: Any, caplog: pytest.LogCaptureFixture
) -> None:
    created = ensure_first_admin(db)
    assert created is not None
    assert created.is_admin is True
    assert created.email == ADMIN_EMAIL
    assert ensure_first_admin(db) is None  # somebody exists now

    caplog.set_level(logging.WARNING, logger="openint.users")
    db.rollback()
    set_env(OPENINT_ADMIN_EMAIL=None, OPENINT_ADMIN_PASSWORD=None)
    assert ensure_first_admin(db) is None
    assert "create-admin" in caplog.text


# --------------------------------------------------------------------------
# Login, lockout, audit
# --------------------------------------------------------------------------


def test_login_sets_an_httponly_session_cookie_and_a_readable_csrf_cookie(
    clean_db: None,
) -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            LOGIN, json={"email": f"  {ADMIN_EMAIL.upper()} ", "password": ADMIN_PASSWORD}
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["user"]["email"] == ADMIN_EMAIL
        assert body["csrf_token"] == client.cookies.get(CSRF_COOKIE)

        cookies = {c.split("=", 1)[0]: c for c in response.headers.get_list("set-cookie")}
        assert "httponly" in cookies[SESSION_COOKIE].lower()
        assert "samesite=lax" in cookies[SESSION_COOKIE].lower()
        assert "secure" not in cookies[SESSION_COOKIE].lower()
        assert "httponly" not in cookies[CSRF_COOKIE].lower()
        assert client.get(ME).json()["email"] == ADMIN_EMAIL


def test_secure_cookies_when_configured(clean_db: None, set_env: Any) -> None:
    set_env(OPENINT_SECURE_COOKIES="1")
    with TestClient(create_app()) as client:
        response = client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    session_cookie = next(
        c for c in response.headers.get_list("set-cookie") if c.startswith(f"{SESSION_COOKIE}=")
    )
    assert "secure" in session_cookie.lower()


def test_login_rejects_bad_credentials_generically(clean_db: None) -> None:
    with admin_session():
        pass
    with TestClient(create_app()) as client:
        wrong = client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": "not-the-password"})
        unknown = client.post(LOGIN, json={"email": "nobody@test.local", "password": "whatever"})
    assert wrong.status_code == unknown.status_code == 401
    assert (
        wrong.json()
        == unknown.json()
        == {
            "detail": "Invalid email or password",
            "code": "invalid_credentials",
        }
    )
    assert "set-cookie" not in wrong.headers


def test_login_locks_out_after_five_failures_per_ip_and_email(
    clean_db: None, engine: Engine
) -> None:
    with admin_session():
        pass
    with TestClient(create_app()) as client:
        bad = {"email": ADMIN_EMAIL, "password": "wrong"}
        for _ in range(5):
            assert client.post(LOGIN, json=bad).status_code == 401
        blocked = client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
        assert blocked.status_code == 429
        assert blocked.json()["code"] == "too_many_attempts"
        assert int(blocked.headers["Retry-After"]) >= 1
        # Only this IP + email pair is locked.
        other = client.post(LOGIN, json={"email": "other@test.local", "password": "x"})
        assert other.status_code == 401
    assert audit_ips(engine, "auth.login_failed") == ["testclient"] * 6


def test_successful_login_resets_the_failure_counter(clean_db: None) -> None:
    with admin_session():
        pass
    with TestClient(create_app()) as client:
        for _ in range(4):
            assert (
                client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": "wrong"}).status_code
                == 401
            )
        assert (
            client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}).status_code
            == 200
        )
        for _ in range(4):
            assert (
                client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": "wrong"}).status_code
                == 401
            )
        # Fifth failure after the reset: still a credential error, not a lockout.
        response = client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
        assert response.status_code == 200


def test_login_writes_audit_rows_without_secrets(clean_db: None, engine: Engine) -> None:
    with admin_session():
        pass
    with Session(engine) as session:
        entries = session.scalars(select(AuditLog).where(AuditLog.action == "auth.login")).all()
    assert len(entries) == 1
    assert entries[0].ip == "testclient"
    assert entries[0].user_id is not None
    assert ADMIN_PASSWORD not in str(entries[0].details)


def test_proxy_headers_are_trusted_only_when_enabled(
    clean_db: None, set_env: Any, engine: Engine
) -> None:
    with TestClient(create_app()) as client:
        login(client)
    assert audit_ips(engine, "auth.login") == ["testclient"]

    set_env(OPENINT_BEHIND_PROXY="1")
    with TestClient(create_app()) as client:
        client.post(
            LOGIN,
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
            headers={"X-Forwarded-For": "198.51.100.7, 203.0.113.9", "X-Forwarded-Proto": "https"},
        )
    assert audit_ips(engine, "auth.login") == ["testclient", "203.0.113.9"]


# --------------------------------------------------------------------------
# CSRF
# --------------------------------------------------------------------------


def test_cookie_authenticated_mutations_require_the_csrf_header(admin_client: TestClient) -> None:
    payload = {"name": "NoCSRF", "homepage_url": "https://noc.example.com/"}
    missing = admin_client.post(SOURCES, json=payload)
    assert missing.status_code == 403
    assert missing.json() == {
        "detail": "Missing or invalid CSRF token: send the openint_csrf cookie value in the "
        "X-CSRF-Token header",
        "code": "csrf_failed",
    }
    forged = admin_client.post(SOURCES, json=payload, headers={"X-CSRF-Token": "forged"})
    assert forged.status_code == 403

    # Reads never need it; writes with the double-submit token succeed.
    assert admin_client.get(SOURCES).status_code == 200
    created = admin_client.post(SOURCES, json=payload, headers=csrf_headers(admin_client))
    assert created.status_code == 201, created.text

    # A CSRF cookie planted by an attacker, echoed in the header, is rejected:
    # the token is bound (HMAC) to the session cookie.
    replace_cookie(admin_client, CSRF_COOKIE, "planted")
    planted = admin_client.post(SOURCES, json=payload, headers={"X-CSRF-Token": "planted"})
    assert planted.status_code == 403
    assert planted.json()["code"] == "csrf_failed"


# --------------------------------------------------------------------------
# Logout and sessions
# --------------------------------------------------------------------------


def test_logout_clears_the_session(admin_client: TestClient, engine: Engine) -> None:
    response = admin_client.post(f"{API}/auth/logout", headers=csrf_headers(admin_client))
    assert response.status_code == 204
    assert SESSION_COOKIE not in admin_client.cookies
    assert CSRF_COOKIE not in admin_client.cookies
    assert admin_client.get(ME).status_code == 401
    assert audit_ips(engine, "auth.logout") == ["testclient"]


def test_me_never_leaks_credentials(admin_client: TestClient) -> None:
    me = admin_client.get(ME).json()
    assert me["email"] == ADMIN_EMAIL
    assert not {"password_hash", "totp_secret", "token_hash"} & set(me)


def test_unauthenticated_and_invalid_bearer_requests_are_rejected(clean_db: None) -> None:
    with TestClient(create_app()) as client:
        anonymous = client.get(SOURCES)
        assert anonymous.status_code == 401
        assert anonymous.json()["code"] == "not_authenticated"
        for value in ("oit_zzzzzzzz_unknown", "garbage", "Bearer"):
            response = client.get(SOURCES, headers={"Authorization": f"Bearer {value}"})
            assert response.status_code == 401
            assert response.json()["code"] == "invalid_token"
            assert response.headers["www-authenticate"] == "Bearer"


def test_sessions_are_renewed_after_half_the_ttl_and_rejected_when_expired(
    admin_client: TestClient, engine: Engine
) -> None:
    with Session(engine) as session:
        user = session.scalars(select(User).where(User.email == ADMIN_EMAIL)).one()
        renewed = issue_session(user, now=datetime.now(UTC) - timedelta(days=5))
        expired = issue_session(user, now=datetime.now(UTC) - timedelta(days=8))

    replace_cookie(admin_client, SESSION_COOKIE, renewed.token)
    response = admin_client.get(ME)
    assert response.status_code == 200
    issued = [
        c for c in response.headers.get_list("set-cookie") if c.startswith(f"{SESSION_COOKIE}=")
    ]
    assert len(issued) == 1
    assert not issued[0].startswith(f"{SESSION_COOKIE}={renewed.token}")
    assert admin_client.get(ME).status_code == 200  # the renewed cookie is valid

    replace_cookie(admin_client, SESSION_COOKIE, expired.token)
    response = admin_client.get(ME)
    assert response.status_code == 401
    assert response.json()["code"] == "session_invalid"


def test_tampered_session_cookie_is_rejected(admin_client: TestClient) -> None:
    cookie = admin_client.cookies.get(SESSION_COOKIE)
    assert cookie, "no session cookie: sign in first"
    replace_cookie(admin_client, SESSION_COOKIE, cookie[:-2] + "aa")
    response = admin_client.get(ME)
    assert response.status_code == 401


def test_change_password_rotates_sessions_and_requires_the_current_one(
    admin_client: TestClient,
) -> None:
    old_cookie = admin_client.cookies.get(SESSION_COOKIE)
    assert old_cookie, "no session cookie: sign in first"
    url = f"{API}/auth/change-password"
    headers = csrf_headers(admin_client)

    wrong = admin_client.post(
        url, json={"current_password": "nope", "new_password": NEW_PASSWORD}, headers=headers
    )
    assert wrong.status_code == 400
    assert wrong.json()["code"] == "invalid_password"
    short = admin_client.post(
        url, json={"current_password": ADMIN_PASSWORD, "new_password": "short"}, headers=headers
    )
    assert short.status_code == 422
    assert short.json()["code"] == "validation_error"
    same = admin_client.post(
        url,
        json={"current_password": ADMIN_PASSWORD, "new_password": ADMIN_PASSWORD},
        headers=headers,
    )
    assert same.status_code == 422
    assert same.json()["code"] == "password_unchanged"

    changed = admin_client.post(
        url,
        json={"current_password": ADMIN_PASSWORD, "new_password": NEW_PASSWORD},
        headers=headers,
    )
    assert changed.status_code == 200, changed.text
    new_cookie = admin_client.cookies.get(SESSION_COOKIE)
    assert new_cookie, "no session cookie after rotation"
    assert new_cookie != old_cookie
    assert admin_client.get(ME).status_code == 200

    replace_cookie(admin_client, SESSION_COOKIE, old_cookie)
    assert admin_client.get(ME).status_code == 401  # the old session is dead
    replace_cookie(admin_client, SESSION_COOKIE, new_cookie)

    stale = admin_client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert stale.status_code == 401
    fresh = admin_client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": NEW_PASSWORD})
    assert fresh.status_code == 200


# --------------------------------------------------------------------------
# Two-factor (TOTP)
# --------------------------------------------------------------------------


def test_totp_enable_then_login_requires_the_code(admin_client: TestClient) -> None:
    secret = enable_totp(admin_client)

    # Enabled: no second setup, and the code is now mandatory at login.
    again = admin_client.post(f"{API}/auth/totp/setup", headers=csrf_headers(admin_client))
    assert again.status_code == 409
    assert (
        admin_client.post(f"{API}/auth/logout", headers=csrf_headers(admin_client)).status_code
        == 204
    )

    missing = admin_client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert missing.status_code == 401
    assert missing.json()["code"] == "totp_required"
    wrong = admin_client.post(
        LOGIN,
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD, "totp_code": invalid_code(secret)},
    )
    assert wrong.status_code == 401
    assert wrong.json()["code"] == "invalid_credentials"
    good = login(admin_client, totp_code=valid_code(secret))
    assert good["user"]["totp_enabled"] is True


def test_totp_confirm_rejects_a_wrong_code_and_requires_setup(admin_client: TestClient) -> None:
    confirm = f"{API}/auth/totp/confirm"
    no_setup = admin_client.post(
        confirm, json={"code": "123456"}, headers=csrf_headers(admin_client)
    )
    assert no_setup.status_code == 400
    assert no_setup.json()["code"] == "totp_not_setup"

    setup = admin_client.post(f"{API}/auth/totp/setup", headers=csrf_headers(admin_client))
    secret = str(setup.json()["secret"])
    assert setup.json()["otpauth_url"].startswith("otpauth://totp/")
    bad = admin_client.post(
        confirm, json={"code": invalid_code(secret)}, headers=csrf_headers(admin_client)
    )
    assert bad.status_code == 400
    assert bad.json()["code"] == "invalid_totp"
    malformed = admin_client.post(confirm, json={"code": "abc"}, headers=csrf_headers(admin_client))
    assert malformed.status_code == 422
    # Still disabled, so the password alone is enough.
    assert (
        admin_client.post(
            LOGIN, json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}
        ).status_code
        == 200
    )


def test_totp_disable_requires_password_and_code(admin_client: TestClient) -> None:
    secret = enable_totp(admin_client)
    url = f"{API}/auth/totp/disable"
    headers = csrf_headers(admin_client)
    wrong_password = admin_client.post(
        url, json={"password": "nope", "code": valid_code(secret)}, headers=headers
    )
    assert wrong_password.status_code == 400
    assert wrong_password.json()["code"] == "invalid_password"
    wrong_code = admin_client.post(
        url, json={"password": ADMIN_PASSWORD, "code": invalid_code(secret)}, headers=headers
    )
    assert wrong_code.status_code == 400
    assert wrong_code.json()["code"] == "invalid_totp"
    disabled = admin_client.post(
        url, json={"password": ADMIN_PASSWORD, "code": valid_code(secret)}, headers=headers
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["totp_enabled"] is False
    plain = admin_client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert plain.status_code == 200


# --------------------------------------------------------------------------
# API tokens
# --------------------------------------------------------------------------


def test_token_lifecycle_create_use_revoke(clean_db: None, engine: Engine) -> None:
    with admin_session() as admin:
        created = mint_token(admin, scopes=["sources:read", "stats:read"], name="ci")
        token = str(created["token"])
        assert token.startswith("oit_")
        assert created["prefix"] == token[4:12]
        listed = admin.get(f"{API}/tokens").json()
        assert [item["prefix"] for item in listed] == [created["prefix"]]
        assert listed[0]["name"] == "ci"
        assert listed[0]["scopes"] == ["sources:read", "stats:read"]
        assert listed[0]["last_used_at"] is None
        assert "token" not in listed[0] and "token_hash" not in listed[0]
        with Session(engine) as session:
            stored = session.scalars(select(ApiToken)).one()
            assert stored.token_hash != token and stored.prefix == created["prefix"]

    with bearer_session(token) as client:
        assert client.get(SOURCES).status_code == 200
        assert client.get(ME).json()["email"] == ADMIN_EMAIL
        assert SESSION_COOKIE not in client.cookies

    with admin_session() as admin:
        assert admin.get(f"{API}/tokens").json()[0]["last_used_at"] is not None
        unknown = admin.post(f"{API}/tokens/{uuid4()}/revoke", headers=csrf_headers(admin))
        assert unknown.status_code == 404
        revoked = admin.post(f"{API}/tokens/{created['id']}/revoke", headers=csrf_headers(admin))
        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["revoked_at"] is not None

    with bearer_session(token) as client:
        response = client.get(SOURCES)
        assert response.status_code == 401
        assert response.json()["code"] == "token_revoked"
    assert audit_ips(engine, "token.create") == ["testclient"]
    assert audit_ips(engine, "token.revoke") == ["testclient"]


def test_token_expiry(clean_db: None, engine: Engine) -> None:
    with admin_session() as admin:
        minted = mint_token(
            admin,
            scopes=["sources:read"],
            expires_at=(datetime.now(UTC) + timedelta(days=1)).isoformat(),
        )
        past = admin.post(
            f"{API}/tokens",
            json={
                "name": "past",
                "scopes": ["sources:read"],
                "expires_at": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
            },
            headers=csrf_headers(admin),
        )
        assert past.status_code == 422
    with Session(engine) as session:
        stored = session.get(ApiToken, minted["id"])
        assert stored is not None
        stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()
    with bearer_session(str(minted["token"])) as client:
        response = client.get(SOURCES)
        assert response.status_code == 401
        assert response.json()["code"] == "token_expired"


def test_token_scopes_are_enforced_and_bearer_needs_no_csrf(clean_db: None) -> None:
    with admin_session() as admin:
        read_only = str(mint_token(admin, scopes=["sources:read"])["token"])
        full = str(mint_token(admin, scopes=["admin"])["token"])
    payload = {"name": "By Token", "homepage_url": "https://token.example.com/"}

    with bearer_session(read_only) as client:
        assert client.get(SOURCES).status_code == 200
        denied = client.post(SOURCES, json=payload)  # no CSRF header, no cookie
        assert denied.status_code == 403
        assert denied.json()["code"] == "insufficient_scope"
        assert client.get(f"{API}/stats").status_code == 403
        assert client.get(ME).status_code == 200
        admin_only = client.post(f"{API}/tags", json={"name": "nope"})
        assert admin_only.status_code == 403
        assert admin_only.json()["code"] == "forbidden"
        logout = client.post(f"{API}/auth/logout")
        assert logout.status_code == 403
        assert logout.json()["code"] == "session_required"
        assert client.get(f"{API}/sources").json()["total"] == 0

    with bearer_session(full) as client:
        created = client.post(SOURCES, json=payload)  # Bearer: no CSRF needed
        assert created.status_code == 201, created.text
        tag = client.post(f"{API}/tags", json={"name": "ok"})
        assert tag.status_code == 201
        assert client.get(f"{API}/stats").status_code == 200


def test_token_management_requires_an_administrator(clean_db: None, engine: Engine) -> None:
    with Session(engine) as session:
        session.add(
            User(
                email="bob@test.local",
                username="bob",
                display_name="Bob",
                password_hash=hash_password("BobPass123!"),
            )
        )
        session.commit()
    with TestClient(create_app()) as client:
        login(client, email="bob@test.local", password="BobPass123!")
        assert client.get(ME).json()["is_admin"] is False
        denied = client.get(f"{API}/tokens")
        assert denied.status_code == 403
        assert denied.json()["code"] == "forbidden"
        created = client.post(f"{API}/tags", json={"name": "nope"}, headers=csrf_headers(client))
        assert created.status_code == 403
        # Bob can still use the catalog.
        assert client.get(SOURCES).status_code == 200


# --------------------------------------------------------------------------
# Middleware
# --------------------------------------------------------------------------


def test_rate_limit_middleware(clean_db: None, set_env: Any) -> None:
    set_env(OPENINT_RATE_LIMIT_ENABLED="1", OPENINT_RATE_LIMIT_RPM="3")
    with TestClient(create_app()) as client:
        for _ in range(4):
            assert client.get(f"{API}/health").status_code == 200  # exempt
        for _ in range(3):
            assert client.get(ME).status_code == 401
        limited = client.get(ME)
        assert limited.status_code == 429
        assert limited.json() == {
            "detail": "Rate limit exceeded, slow down",
            "code": "rate_limited",
        }
        assert int(limited.headers["Retry-After"]) >= 1


def test_cors_is_only_enabled_when_origins_are_configured(clean_db: None, set_env: Any) -> None:
    request_headers = {
        "Origin": "https://app.example.com",
        "Access-Control-Request-Method": "POST",
    }
    with TestClient(create_app()) as client:
        preflight = client.options(LOGIN, headers=request_headers)
    assert "access-control-allow-origin" not in preflight.headers

    set_env(OPENINT_CORS_ORIGINS="https://app.example.com, https://other.example.com")
    with TestClient(create_app()) as client:
        preflight = client.options(LOGIN, headers=request_headers)
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "https://app.example.com"


def test_cors_refuses_the_wildcard_origin(set_env: Any) -> None:
    # The middleware allows credentials, so "*" would let any site read
    # authenticated responses: the application refuses to start.
    for value in ("*", "https://app.example.com, *"):
        set_env(OPENINT_CORS_ORIGINS=value)
        with pytest.raises(ValidationError, match="OPENINT_CORS_ORIGINS"):
            create_app()


# --------------------------------------------------------------------------
# Error shape and CLI
# --------------------------------------------------------------------------


def test_unhandled_errors_use_the_json_shape_too(clean_db: None) -> None:
    app = create_app()

    @app.get(f"{API}/boom")
    async def boom() -> None:
        raise RuntimeError("boom")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get(f"{API}/boom")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error", "code": "internal_error"}
    assert "boom" not in response.text  # no internals leak to the client


def test_errors_share_one_json_shape(clean_db: None) -> None:
    with TestClient(create_app()) as client:
        unknown_route = client.get(f"{API}/does-not-exist")
        assert unknown_route.status_code == 404
        assert unknown_route.json() == {"detail": "Not Found", "code": "not_found"}

        invalid = client.post(LOGIN, json={"email": "admin@test.local"})
        assert invalid.status_code == 422
        body = invalid.json()
        assert isinstance(body["detail"], str) and body["code"] == "validation_error"
        assert body["errors"] == [{"field": "password", "message": "Field required"}]

        bad_uuid = client.get(f"{SOURCES}/not-a-uuid")
        assert bad_uuid.status_code in {401, 422}
        assert bad_uuid.json()["code"] in {"not_authenticated", "validation_error"}

        forbidden_field = client.post(
            LOGIN, json={"email": "a@b.co", "password": "x", "admin": True}
        )
        assert forbidden_field.status_code == 422


def test_create_admin_cli(clean_db: None, engine: Engine, database_url: str) -> None:
    def cli(password: str, email: str = "cli@test.local", url: str = database_url) -> int:
        return users_cli(
            [
                "create-admin",
                "--email",
                email,
                "--password",
                password,
                "--database-url",
                url,
            ]
        )

    assert cli("CliPass123!") == 0
    with Session(engine) as session:
        user = session.scalar(select(User).where(User.email == "cli@test.local"))
        assert user is not None and user.is_admin is True
    assert cli("OtherPass123!") == 0  # idempotent: promotes the existing account
    assert user_count(engine) == 1

    assert cli("short", email="weak@test.local") == 1  # password policy
    assert (
        cli(
            "CliPass123!",
            email="down@test.local",
            url="postgresql+psycopg://u:p@127.0.0.1:1/openint",
        )
        == 2
    )
    assert user_count(engine) == 1
