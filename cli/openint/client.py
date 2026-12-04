"""HTTP client for the OpenINT Hub REST API (``{url}/api/v1``).

Errors are raised as ``CliError`` with the documented exit codes: 2 for
authentication (401) or scope (403) problems, 3 when the API reports a missing
resource, 4 when it cannot be reached. Timeouts are 10 s and nothing is
retried.
"""

from __future__ import annotations

import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, NoReturn

import httpx

from openint import __version__
from openint.config import Config, api_base
from openint.output import (
    EXIT_AUTH,
    EXIT_ERROR,
    EXIT_NOT_FOUND,
    EXIT_UNREACHABLE,
    CliError,
    State,
)

TIMEOUT = 10.0
TLS_HINT = " (certificat TLS refusé ; utilisez --insecure pour l'ignorer)"
TLS_HINT_EN = " (TLS certificate rejected; use --insecure to skip verification)"


def _detail_text(detail: Any) -> str:
    """The API sends a string; FastAPI's default validation errors are a list."""
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        parts = [
            str(item.get("msg", item)) if isinstance(item, dict) else str(item) for item in detail
        ]
        return "; ".join(parts)
    return ""


def _tls_failure(exc: BaseException) -> bool:
    current: BaseException | None = exc
    while current is not None:
        if isinstance(current, ssl.SSLCertVerificationError):
            return True
        if "CERTIFICATE_VERIFY_FAILED" in str(current):
            return True
        current = current.__cause__
    return False


class ApiClient:
    """Synchronous client; use as a context manager so the pool is closed."""

    def __init__(self, state: State, config: Config, *, insecure: bool = False) -> None:
        self.state = state
        if config.url is None:
            state.fail(
                "URL du serveur non configurée : utilisez --url, la variable OPENINT_URL "
                "ou `openint config set url ...`",
                code="config",
                message_en=(
                    "Server URL is not configured: use --url, the OPENINT_URL environment "
                    "variable or 'openint config set url ...'"
                ),
            )
        self.base_url = api_base(config.url)
        headers = {"Accept": "application/json", "User-Agent": f"openint-cli/{__version__}"}
        if config.token:
            headers["Authorization"] = f"Bearer {config.token}"
        self.has_token = bool(config.token)
        self._client = httpx.Client(
            base_url=self.base_url,
            headers=headers,
            timeout=httpx.Timeout(TIMEOUT),
            verify=not insecure,
        )

    def __enter__(self) -> ApiClient:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._client.close()

    def require_token(self) -> ApiClient:
        """Fail with exit code 2 when no token is configured at all."""
        if not self.has_token:
            self.state.fail(
                "Aucun token API configuré : créez-en un dans l'interface (Paramètres > API "
                "tokens) puis `openint config set token ...` (ou OPENINT_TOKEN, --token)",
                code="missing_token",
                exit_code=EXIT_AUTH,
                message_en=(
                    "No API token configured: create one in the web UI (Settings > API tokens), "
                    "then run 'openint config set token ...' (or set OPENINT_TOKEN / --token)"
                ),
            )
        return self

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self._request("GET", path, params=params)

    def post(self, path: str, json: dict[str, Any] | None = None) -> Any:
        return self._request("POST", path, json=json)

    @contextmanager
    def stream(
        self, method: str, path: str, params: dict[str, Any] | None = None
    ) -> Iterator[httpx.Response]:
        """Yields a successful (2xx) response for chunked reading (exports)."""
        with (
            self._guard(),
            self._client.stream(method, path, params=params) as response,
        ):
            if response.status_code >= 400:
                response.read()
                raise self._http_error(response)
            yield response

    @contextmanager
    def _guard(self) -> Iterator[None]:
        """Turns httpx exceptions into exit code 4 (unreachable) or 1."""
        try:
            yield
        except httpx.TimeoutException:
            self._unreachable(f"délai de {TIMEOUT:g} s dépassé", f"timed out after {TIMEOUT:g} s")
        except httpx.TransportError as exc:
            hint = TLS_HINT if _tls_failure(exc) else ""
            self._unreachable(f"{exc}{hint}", f"{exc}{TLS_HINT_EN if hint else ''}")
        except httpx.HTTPError as exc:
            self.state.fail(
                f"Erreur de communication avec l'API : {exc}",
                code="network",
                message_en=f"HTTP error while talking to the API: {exc}",
            )

    def _unreachable(self, reason: str, reason_en: str) -> NoReturn:
        self.state.fail(
            f"API injoignable ({self.base_url}) : {reason}",
            code="unreachable",
            exit_code=EXIT_UNREACHABLE,
            message_en=f"API unreachable ({self.base_url}): {reason_en}",
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        with self._guard():
            response = self._client.request(method, path, params=params, json=json)
        if response.status_code >= 400:
            raise self._http_error(response)
        return self._decode(response, path)

    def _decode(self, response: httpx.Response, path: str) -> Any:
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            content_type = response.headers.get("content-type", "inconnu")
            self.state.fail(
                f"Réponse inattendue de l'API pour {path} : JSON attendu, reçu {content_type}",
                code="invalid_response",
                message_en=f"Unexpected API response for {path}: expected JSON, got {content_type}",
            )

    def _http_error(self, response: httpx.Response) -> CliError:
        status = response.status_code
        try:
            body: Any = response.json()
        except ValueError:
            body = {}
        body = body if isinstance(body, dict) else {}
        detail = _detail_text(body.get("detail")) or response.reason_phrase or "erreur inconnue"
        raw_code = body.get("code")
        api_code = raw_code if isinstance(raw_code, str) else None
        state = self.state
        if status == 401:
            return CliError(
                state,
                f"Authentification refusée (401) : {detail}. Vérifiez votre token "
                "(OPENINT_TOKEN, --token ou `openint config set token`)",
                code="unauthorized",
                exit_code=EXIT_AUTH,
                message_en=(
                    f"Unauthorized (401): {detail}. Check your API token "
                    "(OPENINT_TOKEN, --token or 'openint config set token')"
                ),
                http_status=status,
                api_code=api_code,
            )
        if status == 403:
            return CliError(
                state,
                f"Accès refusé (403) : {detail}",
                code="forbidden",
                exit_code=EXIT_AUTH,
                message_en=f"Forbidden (403): {detail}",
                http_status=status,
                api_code=api_code,
            )
        if status == 404 and api_code:
            return CliError(
                state,
                f"Introuvable (404) : {detail}",
                code="not_found",
                exit_code=EXIT_NOT_FOUND,
                message_en=f"Not found (404): {detail}",
                http_status=status,
                api_code=api_code,
            )
        if status == 404:
            # A missing resource carries an API code; a bare 404 means the
            # endpoint itself is not served by this API version.
            endpoint = f"{response.request.method} {response.request.url.path}"
            return CliError(
                state,
                f"Endpoint absent de cette version de l'API (404) : {endpoint}",
                code="endpoint_not_found",
                exit_code=EXIT_ERROR,
                message_en=f"Endpoint not served by this API version (404): {endpoint}",
                http_status=status,
            )
        if status >= 500:
            return CliError(
                state,
                f"Erreur du serveur ({status}) : {detail}",
                code="server_error",
                exit_code=EXIT_ERROR,
                message_en=f"Server error ({status}): {detail}",
                http_status=status,
                api_code=api_code,
            )
        return CliError(
            state,
            f"Requête refusée ({status}) : {detail}",
            code="request_rejected",
            exit_code=EXIT_ERROR,
            message_en=f"Request rejected ({status}): {detail}",
            http_status=status,
            api_code=api_code,
        )
