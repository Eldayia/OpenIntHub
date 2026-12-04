"""SSRF guard: block matrix, allow matrix, pinning mechanism, redirects.

Nothing here touches the network except the deliberately local HTTP
server (bound to 127.0.0.1 with the guard's development escape hatch);
DNS resolution is always monkeypatched.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast

import httpx
import pytest

from app.verification.ssrf import (
    DnsResolutionError,
    SafeHttpClient,
    SsrfBlockedError,
    ValidatedTarget,
    fetch_checked,
    validate_url,
)
from app.verification.types import FetchError, VerifySettings

GLOBAL_IP = "93.184.216.34"  # globally routable (example.com's address)


def patch_resolver(
    monkeypatch: pytest.MonkeyPatch,
    mapping: dict[str, list[str]] | None = None,
    *,
    default: list[str] | None = None,
) -> None:
    """Replace DNS resolution with a canned table (never a real lookup)."""

    def fake(hostname: str, *, lifetime: float = 5.0) -> list[str]:
        if mapping and hostname in mapping:
            return list(mapping[hostname])
        if default is not None:
            return list(default)
        raise DnsResolutionError(f"nxdomain: {hostname}")

    monkeypatch.setattr("app.verification.ssrf.resolve_hostname", fake)


class StubTransport(httpx.BaseTransport):
    """httpx transport recording every request and replying via a handler."""

    def __init__(self, handler: Callable[[httpx.Request], httpx.Response]) -> None:
        self.handler = handler
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://127.0.0.1./",
        "http://127.1/",
        "http://0x7f000001/",
        "http://0x7f.0.0.1/",
        "http://2130706433/",
        "http://0177.0.0.1/",
        "http://0/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[2002:7f00:1::]/",
        "http://[2001::127.0.0.1]/",
        # Teredo stores the client IPv4 bitwise-inverted: this is the
        # encoding of 127.0.0.1.
        "http://[2001::128.255.255.254]/",
        "http://169.254.169.254/",
        "http://10.0.0.1/",
        "http://192.168.1.1/",
        "http://172.16.0.1/",
        "file:///etc/passwd",
        "gopher://x",
        "ftp://x",
        "https://example.com:8080/",
        "http://user:secret@example.com/",
    ],
)
def test_blocked_urls(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, default=[GLOBAL_IP])
    with pytest.raises(SsrfBlockedError):
        validate_url(url)


def test_localhost_resolving_to_loopback_is_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, {"localhost": ["127.0.0.1"]})
    with pytest.raises(SsrfBlockedError, match="resolved_address_not_public"):
        validate_url("http://localhost/")


def test_cloud_metadata_hostname_is_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, {"metadata.google.internal": ["169.254.169.254"]})
    with pytest.raises(SsrfBlockedError, match="169.254.169.254"):
        validate_url("http://metadata.google.internal/latest/meta-data")


def test_dns_rebind_mixed_records_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any non-global resolved address rejects the whole fetch (the guard
    fails on the first offending record; 203.0.113.10 is documentation
    space and already non-global)."""
    patch_resolver(monkeypatch, {"example.com": ["203.0.113.10", "127.0.0.1"]})
    with pytest.raises(SsrfBlockedError, match="resolved_address_not_public"):
        validate_url("https://example.com/")


def test_nxdomain_is_an_operational_failure_not_a_block(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch)  # raises DnsResolutionError for everything
    with pytest.raises(DnsResolutionError):
        validate_url("https://gone.example.com/")
    result = fetch_checked("https://gone.example.com/", settings=VerifySettings())
    assert result.ok is False
    assert result.error is FetchError.DNS_FAILURE
    assert "nxdomain" in (result.blocked_reason or "")


def test_validate_url_normalizes_and_allows(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, {"example.com": [GLOBAL_IP]})
    target = validate_url("https://Example.com./path?q=1")
    assert isinstance(target, ValidatedTarget)
    assert target.scheme == "https"
    assert target.hostname == "example.com"
    assert target.port == 443
    assert target.netloc == "example.com"
    assert target.url == "https://example.com/path?q=1"
    assert target.resolved_ips == (GLOBAL_IP,)
    assert target.connect_ip == GLOBAL_IP


def test_safe_client_pins_ip_host_and_sni(monkeypatch: pytest.MonkeyPatch) -> None:
    """The transport must see the validated IP in the URL, the original
    hostname in the Host header and in the SNI extension."""
    patch_resolver(monkeypatch, {"example.com": [GLOBAL_IP]})
    transport = StubTransport(lambda request: httpx.Response(200, text="ok", request=request))
    target = validate_url("https://example.com/x")
    with SafeHttpClient(target, settings=VerifySettings(), transport=transport) as client:
        response = client.send()
        response.close()
    [request] = transport.requests
    assert request.url.host == GLOBAL_IP
    assert request.headers["host"] == "example.com"
    assert request.extensions["sni_hostname"] == "example.com"
    assert request.headers["user-agent"].startswith("OpenINTHub-Verifier")


def test_safe_client_rejects_other_methods(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, {"example.com": [GLOBAL_IP]})
    transport = StubTransport(lambda request: httpx.Response(200, text="ok", request=request))
    target = validate_url("https://example.com/x")
    with (
        SafeHttpClient(target, settings=VerifySettings(), transport=transport) as client,
        pytest.raises(ValueError, match="GET"),
    ):
        client.send("POST")


def test_redirect_to_blocked_target_is_flagged_not_followed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patch_resolver(monkeypatch, {"example.com": [GLOBAL_IP]})
    transport = StubTransport(
        lambda request: httpx.Response(
            302, headers={"location": "http://127.0.0.1/admin"}, request=request
        )
    )
    result = fetch_checked("https://example.com/start", transport_factory=lambda: transport)
    assert result.ok is False
    assert result.error is FetchError.BLOCKED
    assert result.redirect_blocked is True
    assert result.redirect_chain[0].url == "https://example.com/start"
    assert result.redirect_chain[0].status == 302
    assert "127.0.0.1" in (result.blocked_reason or "")
    assert len(transport.requests) == 1  # the blocked hop was never fetched


def test_redirects_are_followed_and_revalidated(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, {"example.com": [GLOBAL_IP], "www.example.com": [GLOBAL_IP]})
    transport = StubTransport(
        lambda request: (
            httpx.Response(301, headers={"location": "https://www.example.com/b"}, request=request)
            if request.url.path == "/a"
            else httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                text="<html><head><title>Moved</title></head></html>",
                request=request,
            )
        )
    )
    result = fetch_checked("https://example.com/a", transport_factory=lambda: transport)
    assert result.ok is True
    assert result.status_code == 200
    assert result.final_url == "https://www.example.com/b"
    assert [(hop.url, hop.status) for hop in result.redirect_chain] == [
        ("https://example.com/a", 301),
        ("https://www.example.com/b", 200),
    ]
    assert result.title == "Moved"


def test_redirect_loop_is_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, default=[GLOBAL_IP])
    transport = StubTransport(
        lambda request: httpx.Response(302, headers={"location": "/again"}, request=request)
    )
    settings = VerifySettings(max_redirects=2)
    result = fetch_checked(
        "https://example.com/", settings=settings, transport_factory=lambda: transport
    )
    assert result.ok is False
    assert result.error is FetchError.TOO_MANY_REDIRECTS
    assert len(result.redirect_chain) == 3


def test_transport_timeout_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, default=[GLOBAL_IP])

    def raise_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("connect timed out")

    transport = StubTransport(raise_timeout)
    result = fetch_checked("https://example.com/", transport_factory=lambda: transport)
    assert result.ok is False
    assert result.error is FetchError.TIMEOUT
    assert "timed out" in (result.blocked_reason or "")


def test_oversized_body_is_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, default=[GLOBAL_IP])
    transport = StubTransport(
        lambda request: httpx.Response(
            200, headers={"content-length": str(5 * 1024 * 1024)}, content=b"", request=request
        )
    )
    result = fetch_checked("https://example.com/", transport_factory=lambda: transport)
    assert result.ok is False
    assert result.error is FetchError.TOO_LARGE
    assert result.status_code == 200


def test_title_and_body_sample_are_extracted(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_resolver(monkeypatch, default=[GLOBAL_IP])
    transport = StubTransport(
        lambda request: httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8", "etag": '"v9"'},
            text="<html><head><title>Cool &amp; Stuff</title></head><body>payload</body></html>",
            request=request,
        )
    )
    result = fetch_checked("https://example.com/", transport_factory=lambda: transport)
    assert result.ok is True
    assert result.title == "Cool & Stuff"
    assert "payload" in result.body_sample
    assert result.headers["etag"] == '"v9"'


class _RecordingHTTPServer(ThreadingHTTPServer):
    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self.received: list[dict[str, str]] = []


class _EchoHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        cast(_RecordingHTTPServer, self.server).received.append(dict(self.headers.items()))
        body = b"<html><head><title>Local OK</title></head><body>hello</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture
def local_server() -> Iterator[_RecordingHTTPServer]:
    server = _RecordingHTTPServer(("127.0.0.1", 0), _EchoHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_fetch_through_local_server_pins_validated_ip(
    local_server: _RecordingHTTPServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end on a real socket: the server sees the original Host header
    while the connection goes to the validated address."""
    port = int(local_server.server_address[1])
    patch_resolver(monkeypatch, {"example.com": ["127.0.0.1"]})
    settings = VerifySettings(
        allowed_ports={80, 443, port}, allow_private_addresses=True, domain_interval=0.0
    )
    url = f"http://example.com:{port}/page?x=1"
    result = fetch_checked(url, settings=settings)
    assert result.ok is True, result.blocked_reason
    assert result.status_code == 200
    assert result.final_url == url
    assert result.title == "Local OK"
    assert result.resolved_ips == ["127.0.0.1"]
    headers = local_server.received[0]
    assert headers["Host"] == f"example.com:{port}"
    assert "OpenINTHub-Verifier" in headers["User-Agent"]
