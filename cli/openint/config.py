"""Configuration: resolution order and the ``openint/config.toml`` file.

For each of ``url`` and ``token`` the first value found wins: command line
flag, then environment (``OPENINT_URL``, ``OPENINT_TOKEN``), then the config
file (``$XDG_CONFIG_HOME/openint/config.toml``, by default
``~/.config/openint/config.toml``). The file is written by ``openint config
init`` and ``openint config set`` and only read through ``tomllib``.
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import typer

from openint.output import State

URL_ENV = "OPENINT_URL"
TOKEN_ENV = "OPENINT_TOKEN"
API_PREFIX = "/api/v1"
TOKEN_PATTERN = re.compile(r"^oit_[0-9a-f]{8}_\S+$")

_KEYS = ("url", "token")
_HEADER = (
    "# openint CLI - fichier de configuration.",
    "# Géré par `openint config init` et `openint config set` ; modifiable à la main.",
)
_PLACEHOLDERS = {"url": "https://hub.example.com", "token": "oit_xxxxxxxx_xxxxxxxxxxxxxxxx"}
_SECTION = re.compile(r'^\s*\[\s*"?([A-Za-z0-9_.-]+)"?\s*\]')


@dataclass(frozen=True)
class Config:
    """Resolved settings: a value is ``None`` when nothing configures it."""

    url: str | None
    token: str | None
    url_source: str | None  # "flag", "env" or "file"
    token_source: str | None
    path: Path


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "openint" / "config.toml"


def normalize_url(raw: str, state: State) -> str:
    """Accepts ``hub.example.com`` (https implied) and strips trailing slashes."""
    url = raw.strip()
    if "://" not in url:
        url = f"https://{url}"
    scheme, _, rest = url.partition("://")
    if scheme not in {"http", "https"} or not rest.strip("/"):
        state.fail(
            f"URL de serveur invalide : {raw!r} (attendu : https://hub.example.com)",
            code="config",
            message_en=f"Invalid server URL: {raw!r} (expected https://hub.example.com)",
        )
    return url.rstrip("/")


def api_base(url: str) -> str:
    """``https://hub.example.com`` -> ``https://hub.example.com/api/v1``."""
    return url if url.endswith(API_PREFIX) else url + API_PREFIX


def mask_token(token: str | None) -> str:
    """``oit_1a2b3c4d_secret1234`` -> ``oit_1a2b****...1234``; short values are fully hidden."""
    if not token:
        return ""
    if len(token) <= 12:
        return "****"
    return f"{token[:8]}****...{token[-4:]}"


def check_token_format(token: str, state: State) -> None:
    if not TOKEN_PATTERN.match(token):
        state.fail(
            "Format de token invalide : attendu oit_<8 caractères hexadécimaux>_<secret> "
            "(créez un token dans Paramètres > API tokens)",
            code="config",
            message_en=(
                "Invalid token format: expected oit_<8 hex characters>_<secret> "
                "(create one in Settings > API tokens)"
            ),
        )


def read_file(path: Path, state: State) -> dict[str, str]:
    """Values of the ``[server]`` table: a missing file is empty, an unreadable
    one is ignored with a warning so that flags still work and ``config set``
    can repair it."""
    if not path.is_file():
        return {}
    try:
        with path.open("rb") as handle:
            document = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        typer.echo(f"Avertissement : {path} ignoré ({exc})", err=True)
        return {}
    server = document.get("server")
    if server is None:
        return {}
    if not isinstance(server, dict):
        state.fail(
            f"Section [server] invalide dans {path} : table attendue",
            code="config",
            message_en=f"Invalid [server] section in {path}: expected a table",
        )
    values: dict[str, str] = {}
    for key in _KEYS:
        value: Any = server.get(key)
        if value is None or value == "":
            continue
        if not isinstance(value, str):
            state.fail(
                f"Clé {key!r} invalide dans {path} : chaîne de caractères attendue",
                code="config",
                message_en=f"Invalid {key!r} in {path}: expected a string",
            )
        values[key] = value.strip()
    return values


def resolve(
    *, url_flag: str | None, token_flag: str | None, path: Path, state: State
) -> Config:
    file_values = read_file(path, state)
    raw_url, url_source = _pick(url_flag, os.environ.get(URL_ENV), file_values.get("url"))
    token, token_source = _pick(
        token_flag, os.environ.get(TOKEN_ENV), file_values.get("token")
    )
    url = normalize_url(raw_url, state) if raw_url else None
    return Config(
        url=url,
        token=token,
        url_source=url_source if url else None,
        token_source=token_source if token else None,
        path=path,
    )


def _pick(flag: str | None, env: str | None, file: str | None) -> tuple[str | None, str | None]:
    for value, source in ((flag, "flag"), (env, "env"), (file, "file")):
        if value:
            return value, source
    return None, None


def render_document(values: dict[str, str]) -> str:
    """A complete config file: header, ``[server]`` and both keys (unset ones commented)."""
    lines = [*_HEADER, "", "[server]"]
    for key in _KEYS:
        value = values.get(key)
        lines.append(f"{key} = {json.dumps(value)}" if value else f"# {key} = {_PLACEHOLDERS[key]}")
    return "\n".join(lines) + "\n"


def init_file(path: Path, values: dict[str, str], *, force: bool, state: State) -> None:
    if path.exists() and not force:
        state.fail(
            f"{path} existe déjà : utilisez `openint config set` ou --force pour le remplacer",
            code="config",
            message_en=f"{path} already exists: use 'openint config set' or --force to replace it",
        )
    _write(path, render_document(values), state)


def set_value(path: Path, key: str, value: str, state: State) -> None:
    """Replace or insert ``key = value`` under ``[server]``, keeping the rest
    of the file (comments and other tables included)."""
    try:
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
    except OSError as exc:
        state.fail(
            f"Impossible de lire {path} : {exc}",
            code="config",
            message_en=f"Cannot read {path}: {exc}",
        )
    lines = text.splitlines() or [*_HEADER, ""]
    start = next((i for i, line in enumerate(lines) if _section_name(line) == "server"), None)
    if start is None:
        lines += ["", "[server]"]
        start = len(lines) - 1
    end = next(
        (i for i in range(start + 1, len(lines)) if _section_name(lines[i]) is not None),
        len(lines),
    )
    pattern = re.compile(rf"^\s*{key}\s*=")
    replacement = f"{key} = {json.dumps(value)}"
    for index in range(start + 1, end):
        if pattern.match(lines[index]):
            lines[index] = replacement
            break
    else:
        lines.insert(end, replacement)
    _write(path, "\n".join(lines) + "\n", state)


def _section_name(line: str) -> str | None:
    """``[server]  # comment`` -> ``server``; ``None`` for any other line."""
    match = _SECTION.match(line)
    return match.group(1) if match else None


def _write(path: Path, text: str, state: State) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # The file holds the token: created readable by its owner only.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        path.chmod(0o600)
    except OSError as exc:
        state.fail(
            f"Impossible d'écrire {path} : {exc}",
            code="config",
            message_en=f"Cannot write {path}: {exc}",
        )
