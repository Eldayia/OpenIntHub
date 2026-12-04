"""Error mapping to exit codes, --json error documents, global flags, help."""

from __future__ import annotations

import json
import ssl

import httpx
import pytest
import respx
from typer.main import get_command
from typer.testing import CliRunner

from openint import __version__
from openint.main import app, config_app
from samples import API, PAGE, TOKEN

UNAUTHORIZED = {"detail": "Invalid or unknown API token", "code": "invalid_token"}


def invoke_json(runner: CliRunner, args: list[str]) -> tuple[int, dict[str, object]]:
    result = runner.invoke(app, ["--json", *args])
    assert result.stderr == ""
    return result.exit_code, json.loads(result.stdout)


@pytest.mark.parametrize(
    ("status", "payload", "exit_code", "code"),
    [
        (401, UNAUTHORIZED, 2, "unauthorized"),
        (
            403,
            {
                "detail": "Token lacks the required scope 'sources:read'",
                "code": "insufficient_scope",
            },
            2,
            "forbidden",
        ),
        (404, {"detail": "Source not found", "code": "source_not_found"}, 3, "not_found"),
        (404, {"detail": "Not Found"}, 1, "endpoint_not_found"),
        (409, {"detail": "Duplicate URL", "code": "duplicate"}, 1, "request_rejected"),
        (
            422,
            {
                "detail": "Invalid request: must be an absolute http:// or https:// URL (url)",
                "code": "validation_error",
            },
            1,
            "request_rejected",
        ),
        (429, {"detail": "Too many requests", "code": "rate_limited"}, 1, "request_rejected"),
        (500, {"detail": "Internal server error", "code": "internal_error"}, 1, "server_error"),
        (503, {"detail": "Service Unavailable"}, 1, "server_error"),
    ],
)
def test_http_status_to_exit_code(
    runner: CliRunner,
    configured: str,
    api: respx.MockRouter,
    status: int,
    payload: dict[str, str],
    exit_code: int,
    code: str,
) -> None:
    api.get(f"{API}/sources").mock(return_value=httpx.Response(status, json=payload))
    result = runner.invoke(app, ["list"])
    assert result.exit_code == exit_code
    assert result.stderr.startswith("Erreur : ")
    # A bare 404 is reported as a missing endpoint with its own message.
    if code != "endpoint_not_found":
        assert payload["detail"] in result.stderr
    assert result.stdout == ""
    # Same exit code, JSON error on stdout, nothing on stderr.
    code_json, error = invoke_json(runner, ["list"])
    assert code_json == exit_code
    assert error["error"]["code"] == code
    assert error["error"]["http_status"] == status
    if code != "endpoint_not_found":
        assert payload["detail"] in error["error"]["message"]


def test_401_is_auth_error_with_api_code(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.get(f"{API}/sources").mock(return_value=httpx.Response(401, json=UNAUTHORIZED))
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 2
    assert "Authentification refusée (401) : Invalid or unknown API token" in result.stderr
    exit_code, error = invoke_json(runner, ["list"])
    assert exit_code == 2
    assert error["error"] == {
        "code": "unauthorized",
        "message": "Unauthorized (401): Invalid or unknown API token. Check your API token "
        "(OPENINT_TOKEN, --token or 'openint config set token')",
        "http_status": 401,
        "api_code": "invalid_token",
    }


def test_bare_404_means_missing_endpoint(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.route().mock(return_value=httpx.Response(404, json={"detail": "Not Found"}))
    result = runner.invoke(app, ["submissions"])
    assert result.exit_code == 1
    expected = "Endpoint absent de cette version de l'API (404) : GET /api/v1/submissions"
    assert expected in result.stderr


def test_connection_refused_is_unreachable(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.get(f"{API}/sources").mock(side_effect=httpx.ConnectError("All connection attempts failed"))
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 4
    assert f"Erreur : API injoignable ({API}) : All connection attempts failed" in result.stderr
    exit_code, error = invoke_json(runner, ["list"])
    assert exit_code == 4
    assert error == {
        "error": {
            "code": "unreachable",
            "message": f"API unreachable ({API}): All connection attempts failed",
        }
    }


def test_timeout_is_unreachable(runner: CliRunner, configured: str, api: respx.MockRouter) -> None:
    api.get(f"{API}/sources").mock(side_effect=httpx.ReadTimeout("timed out"))
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 4
    assert "API injoignable" in result.stderr and "délai de 10 s dépassé" in result.stderr


def test_refused_tls_certificate_gives_a_hint(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    error = httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")
    error.__cause__ = ssl.SSLCertVerificationError(1, "certificate verify failed")
    api.get(f"{API}/sources").mock(side_effect=error)
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 4
    assert "API injoignable" in result.stderr
    assert "--insecure" in result.stderr


def test_non_json_response_is_a_generic_error(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.get(f"{API}/sources").mock(
        return_value=httpx.Response(
            200, text="<html>maintenance</html>", headers={"content-type": "text/html"}
        )
    )
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 1
    assert "JSON attendu, reçu text/html" in result.stderr
    exit_code, error = invoke_json(runner, ["list"])
    assert exit_code == 1 and error["error"]["code"] == "invalid_response"


@pytest.mark.parametrize(
    "args",
    [
        ["list", "--bogus"],
        ["nope"],
        ["show"],
        ["list", "--page", "0"],
        ["config", "set", "other", "x"],
        ["--json"],
    ],
)
def test_usage_errors_exit_1_not_2(runner: CliRunner, configured: str, args: list[str]) -> None:
    """The parser exits with 2 by default; 2 is reserved for authentication."""
    result = runner.invoke(app, args)
    assert result.exit_code == 1


@pytest.mark.parametrize("args", [[], ["--url", "https://flag.test"], ["config"]])
def test_no_command_prints_the_help_and_exits_0(runner: CliRunner, args: list[str]) -> None:
    """Global flags but no command: the help page is the answer, not an error."""
    result = runner.invoke(app, args)
    assert result.exit_code == 0
    assert "Usage:" in result.stdout
    assert result.stderr == ""


def test_no_command_with_json_is_a_usage_error(runner: CliRunner) -> None:
    """With --json the same call is a machine-readable usage error instead."""
    exit_code, error = invoke_json(runner, [])
    assert exit_code == 1
    assert error == {
        "error": {"code": "usage", "message": "Missing command; 'openint --help' lists them."}
    }


def test_help_works_for_every_command(runner: CliRunner) -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for name in (
        "search",
        "list",
        "show",
        "verify",
        "add",
        "export",
        "submissions",
        "stats",
        "categories",
        "health",
        "config",
    ):
        assert name in result.stdout
    # Every command of the root (the `config` group included) and of `config`.
    commands = list(get_command(app).commands)
    commands += [f"config {name}" for name in get_command(config_app).commands]
    assert len(commands) == 14
    for name in commands:
        result = runner.invoke(app, [*name.split(" "), "--help"])
        assert result.exit_code == 0, name
        assert "Usage:" in result.stdout


def test_version(runner: CliRunner) -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == f"openint {__version__}"
    result = runner.invoke(app, ["--json", "--version"])
    assert json.loads(result.stdout) == {"name": "openint", "version": __version__}


def test_json_output_has_no_rich_and_nothing_on_stderr(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.get(f"{API}/sources").mock(return_value=httpx.Response(200, json=PAGE))
    result = runner.invoke(app, ["--json", "list"])
    assert result.exit_code == 0
    assert "\x1b" not in result.stdout
    assert json.loads(result.stdout)["items"][0]["name"] == "Shodan"


def test_no_color_removes_ansi(
    runner: CliRunner, configured: str, api: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FORCE_COLOR", "1")
    api.get(f"{API}/sources").mock(return_value=httpx.Response(200, json=PAGE))
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0, result.output
    assert "\x1b[" in result.stdout
    monkeypatch.setenv("FORCE_COLOR", "1")
    result = runner.invoke(app, ["--no-color", "list"])
    assert result.exit_code == 0, result.output
    assert "\x1b[" not in result.stdout
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("NO_COLOR", "1")
    result = runner.invoke(app, ["list"])
    assert "\x1b[" not in result.stdout


def test_insecure_warns_on_stderr(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    api.get(f"{API}/sources").mock(return_value=httpx.Response(200, json=PAGE))
    result = runner.invoke(app, ["--insecure", "--json", "list"])
    assert result.exit_code == 0
    assert "Avertissement" in result.stderr and "--insecure" in result.stderr
    assert json.loads(result.stdout) == PAGE


def test_token_is_never_printed(runner: CliRunner, configured: str, api: respx.MockRouter) -> None:
    api.get(f"{API}/sources").mock(return_value=httpx.Response(401, json=UNAUTHORIZED))
    result = runner.invoke(app, ["--token", TOKEN, "list"])
    assert result.exit_code == 2
    assert TOKEN not in result.output
    exit_code, _ = invoke_json(runner, ["list"])
    assert exit_code == 2


def test_send_bearer_header_and_user_agent(
    runner: CliRunner, configured: str, api: respx.MockRouter
) -> None:
    route = api.get(f"{API}/sources").mock(return_value=httpx.Response(200, json=PAGE))
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0, result.output
    request = route.calls.last.request
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert request.headers["user-agent"].startswith("openint-cli/")
    assert request.headers["accept"] == "application/json"
    assert request.url == f"{API}/sources?sort=name&dir=asc&page=1&per_page=25"
