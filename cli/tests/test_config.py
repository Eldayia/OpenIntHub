"""Configuration: file commands, resolution order (flag > env > file), token masking."""

from __future__ import annotations

import json
import stat
from pathlib import Path

import httpx
import pytest
import respx
from typer.testing import CliRunner

from openint.main import app
from samples import BASE, MASKED, PAGE, TOKEN

FILE_TOKEN = "oit_aaaaaaaa_filefilefile12"
ENV_TOKEN = "oit_bbbbbbbb_envtoken34567"
FLAG_TOKEN = "oit_cccccccc_flagtok123456"


def test_without_server_url_list_fails_as_config_error(runner: CliRunner) -> None:
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 1
    assert "URL du serveur non configurée" in result.stderr
    assert result.stdout == ""
    result = runner.invoke(app, ["--json", "list"])
    assert result.exit_code == 1
    error = json.loads(result.stdout)["error"]
    assert error["code"] == "config"
    assert error["message"].startswith("Server URL is not configured")


@pytest.mark.parametrize("url", [f"{BASE}/", BASE, "hub.test", f"{BASE}/api/v1", f"{BASE}/api/v1/"])
def test_url_from_config_file_is_normalized(
    write_config, runner: CliRunner, api: respx.MockRouter, url: str
) -> None:
    path = write_config(url=url, token=TOKEN)
    assert path.is_file()
    route = api.get("https://hub.test/api/v1/sources").mock(
        return_value=httpx.Response(200, json=PAGE)
    )
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0, result.output
    assert route.calls.last.request.headers["authorization"] == f"Bearer {TOKEN}"


@pytest.mark.parametrize("url", ["ftp://hub.test", "://", "https://"])
def test_invalid_server_url_is_rejected_before_any_request(
    runner: CliRunner, api: respx.MockRouter, url: str
) -> None:
    result = runner.invoke(app, ["--url", url, "list"])
    assert result.exit_code == 1
    assert "URL de serveur invalide" in result.stderr
    assert not api.calls


def test_environment_wins_over_file(
    write_config, runner: CliRunner, api: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_config(url="https://file.test", token=FILE_TOKEN)
    monkeypatch.setenv("OPENINT_URL", "https://env.test")
    monkeypatch.setenv("OPENINT_TOKEN", ENV_TOKEN)
    page = httpx.Response(200, json=PAGE)
    file_route = api.get("https://file.test/api/v1/sources").mock(return_value=page)
    env_route = api.get("https://env.test/api/v1/sources").mock(return_value=page)
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0, result.output
    assert env_route.called and not file_route.called
    assert env_route.calls.last.request.headers["authorization"] == f"Bearer {ENV_TOKEN}"


def test_flags_win_over_environment_and_file(
    write_config, runner: CliRunner, api: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_config(url="https://file.test", token=FILE_TOKEN)
    monkeypatch.setenv("OPENINT_URL", "https://env.test")
    monkeypatch.setenv("OPENINT_TOKEN", ENV_TOKEN)
    page = httpx.Response(200, json=PAGE)
    api.get("https://file.test/api/v1/sources").mock(return_value=page)
    api.get("https://env.test/api/v1/sources").mock(return_value=page)
    flag_route = api.get("https://flag.test/api/v1/sources").mock(return_value=page)
    result = runner.invoke(app, ["--url", "flag.test/", "--token", FLAG_TOKEN, "list"])
    assert result.exit_code == 0, result.output
    assert flag_route.called
    assert flag_route.calls.last.request.headers["authorization"] == f"Bearer {FLAG_TOKEN}"


def test_url_and_token_are_resolved_independently(
    write_config, runner: CliRunner, api: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """URL from the flag, token from the file (no token in the environment)."""
    write_config(url="https://file.test", token=FILE_TOKEN)
    monkeypatch.setenv("OPENINT_URL", "https://env.test")
    flag_route = api.get("https://flag.test/api/v1/sources").mock(
        return_value=httpx.Response(200, json=PAGE)
    )
    result = runner.invoke(app, ["--url", "https://flag.test", "list"])
    assert result.exit_code == 0, result.output
    assert flag_route.calls.last.request.headers["authorization"] == f"Bearer {FILE_TOKEN}"
    # Same resolution for a local command, the flag repeated: URL from the
    # flag, token from the file (nothing in the environment).
    result = runner.invoke(app, ["--json", "--url", "https://flag.test", "config", "show"])
    data = json.loads(result.stdout)
    assert (data["url"], data["url_source"]) == ("https://flag.test", "flag")
    assert (data["token"], data["token_source"]) == ("oit_aaaa****...le12", "file")


def test_config_show_masks_the_token(
    write_config, runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_config(url=BASE, token=TOKEN)
    result = runner.invoke(app, ["config", "show"])
    assert result.exit_code == 0, result.output
    assert MASKED in result.stdout
    assert TOKEN not in result.output
    assert "secretSECRET" not in result.output
    assert BASE in result.stdout and str(path) in result.stdout and "présent" in result.stdout
    result = runner.invoke(app, ["--json", "config", "show"])
    assert json.loads(result.stdout) == {
        "path": str(path),
        "file_exists": True,
        "url": BASE,
        "url_source": "file",
        "token": MASKED,
        "token_source": "file",
    }
    # From the environment too, and without any file.
    monkeypatch.setenv("OPENINT_TOKEN", TOKEN)
    result = runner.invoke(app, ["--json", "config", "show"])
    data = json.loads(result.stdout)
    assert data["token"] == MASKED and data["token_source"] == "env" and data["file_exists"]


def test_config_init_creates_a_private_file(runner: CliRunner, config_file: Path) -> None:
    result = runner.invoke(app, ["config", "init", "--url", BASE, "--token", TOKEN])
    assert result.exit_code == 0, result.output
    assert "Fichier de configuration créé" in result.stdout
    assert TOKEN not in result.output
    assert config_file.is_file()
    assert stat.S_IMODE(config_file.stat().st_mode) == 0o600
    text = config_file.read_text(encoding="utf-8")
    assert f'url = "{BASE}"' in text
    assert f'token = "{TOKEN}"' in text
    # Refuses to overwrite...
    result = runner.invoke(app, ["config", "init"])
    assert result.exit_code == 1
    assert "existe déjà" in result.stderr
    # ...unless forced: the new file has commented placeholders only.
    result = runner.invoke(app, ["config", "init", "--force"])
    assert result.exit_code == 0, result.output
    assert TOKEN not in config_file.read_text(encoding="utf-8")
    result = runner.invoke(app, ["--json", "config", "show"])
    assert json.loads(result.stdout)["url"] is None


def test_config_init_json_and_invalid_values(runner: CliRunner, config_file: Path) -> None:
    result = runner.invoke(app, ["--json", "config", "init", "--url", "hub.test"])
    assert json.loads(result.stdout) == {
        "path": str(config_file),
        "url": "https://hub.test",
        "token": "",
    }
    config_file.unlink()
    result = runner.invoke(app, ["config", "init", "--token", "not-a-token"])
    assert result.exit_code == 1
    assert "Format de token invalide" in result.stderr
    assert not config_file.exists()


def test_config_set_updates_and_preserves_the_rest(write_config, runner: CliRunner) -> None:
    path = write_config(raw='# commentaire\n[server]\nurl = "https://old.test"  # ancien\n')
    result = runner.invoke(app, ["config", "set", "url", BASE])
    assert result.exit_code == 0, result.output
    text = path.read_text(encoding="utf-8")
    assert "# commentaire" in text
    assert f'url = "{BASE}"' in text
    assert "old.test" not in text
    result = runner.invoke(app, ["config", "set", "token", TOKEN])
    assert result.exit_code == 0, result.output
    assert MASKED in result.stdout
    assert TOKEN not in result.output
    assert f'token = "{TOKEN}"' in path.read_text(encoding="utf-8")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    result = runner.invoke(app, ["config", "show"])
    assert result.exit_code == 0, result.output
    assert BASE in result.stdout and MASKED in result.stdout
    result = runner.invoke(app, ["--json", "config", "set", "token", TOKEN])
    assert json.loads(result.stdout) == {
        "path": str(path),
        "key": "token",
        "value": MASKED,
    }


def test_config_set_adds_server_table_after_another_table(write_config, runner: CliRunner) -> None:
    path = write_config(raw='[cli]\ntheme = "dark"\n')
    result = runner.invoke(app, ["config", "set", "url", BASE])
    assert result.exit_code == 0, result.output
    text = path.read_text(encoding="utf-8")
    assert '[cli]\ntheme = "dark"' in text
    assert text.count("[server]") == 1
    assert f'url = "{BASE}"' in text
    result = runner.invoke(app, ["config", "show"])
    assert result.exit_code == 0 and BASE in result.stdout


def test_config_set_rejects_invalid_input(runner: CliRunner) -> None:
    result = runner.invoke(app, ["config", "set", "token", "not-a-token"])
    assert result.exit_code == 1
    assert "Format de token invalide" in result.stderr
    result = runner.invoke(app, ["config", "set", "url", "ftp://hub.test"])
    assert result.exit_code == 1
    assert "URL de serveur invalide" in result.stderr
    result = runner.invoke(app, ["config", "set", "other", "x"])
    assert result.exit_code == 1  # usage error, not the auth code 2


def test_unreadable_config_file_is_ignored_with_a_warning(
    write_config, runner: CliRunner, api: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_config(raw="[server\nurl = oops")
    monkeypatch.setenv("OPENINT_URL", BASE)
    monkeypatch.setenv("OPENINT_TOKEN", TOKEN)
    api.get("https://hub.test/api/v1/sources").mock(return_value=httpx.Response(200, json=PAGE))
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0, result.output
    assert "Avertissement" in result.stderr and "ignoré" in result.stderr
