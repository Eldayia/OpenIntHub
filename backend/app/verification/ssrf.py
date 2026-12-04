"""Strict SSRF guard and the pinned-connection fetcher used by the worker.

Mechanism (per the worker design):

- ``validate_url`` whitelists ``http``/``https``, forbids embedded
  credentials, restricts destination ports to a configurable set,
  normalizes hostnames (lowercase, trailing dot stripped, IDNA), parses
  IP literals including exotic forms (decimal ``2130706433``, octal
  ``0177.0.0.1``, hex ``0x7f000001``, partial ``127.1``), unwraps
  IPv4-mapped/6to4/Teredo IPv6 addresses, then resolves **all** A and
  AAAA records. If any resolved or embedded address is not globally
  routable (loopback, RFC1918, link-local including cloud metadata at
  169.254.169.254, multicast, reserved, unspecified, ...) the fetch is
  refused. A hostname that does not resolve at all is an operational
  ``dns_failure``, never a security block.
- ``SafeHttpClient`` pins the TCP/TLS connection to **one** validated IP
  while preserving the original host identity: the outgoing request URL
  is rewritten to the validated IP (so httpcore connects to that IP and
  never re-resolves the name, closing the DNS-rebinding window), an
  explicit ``Host`` header carries the original netloc, and httpcore's
  ``sni_hostname`` request extension sets the TLS ``server_hostname``.
  TLS certificate verification stays fully enabled (httpx default
  ``verify=True``) and is checked against the *original* hostname, not
  the IP. Proxy environment variables are ignored: the client always
  uses an explicit transport, so no proxy can re-resolve the hostname.
- Redirects are followed manually (max ``max_redirects``): every
  ``Location`` is re-validated through the same guard before being
  fetched; a redirect aimed at a blocked target is flagged
  (``redirect_blocked=True``) and not followed.
"""

from __future__ import annotations

import codecs
import ipaddress
import ssl
import string
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from time import perf_counter
from typing import Any
from urllib.parse import SplitResult, urljoin, urlsplit, urlunsplit

import dns.exception
import dns.resolver
import httpx

from app.verification.types import (
    FetchError,
    FetchResult,
    RedirectHop,
    VerifySettings,
    verify_settings,
)

__all__ = [
    "DnsResolutionError",
    "SafeHttpClient",
    "SsrfBlockedError",
    "ValidatedTarget",
    "fetch_checked",
    "resolve_hostname",
    "validate_url",
]

_REDIRECT_STATUSES = (301, 302, 303, 307, 308)
_IPV6_6TO4 = ipaddress.IPv6Network("2002::/16")
_IPV6_TEREDO = ipaddress.IPv6Network("2001::/32")


class SsrfBlockedError(Exception):
    """Security rejection: the URL (or something it points at) is not fetchable."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class DnsResolutionError(Exception):
    """The hostname could not be resolved (operational, not a security block)."""


@dataclass(frozen=True)
class ValidatedTarget:
    """A URL that passed the guard, with its resolved addresses."""

    url: str
    scheme: str
    hostname: str
    port: int
    netloc: str
    resolved_ips: tuple[str, ...]
    connect_ip: str


def resolve_hostname(hostname: str, *, lifetime: float = 5.0) -> list[str]:
    """Resolve every A and AAAA record for ``hostname``.

    Raises ``DnsResolutionError`` on NXDOMAIN, timeout or when no address
    record exists. Kept synchronous (the worker is sync-first); tests
    monkeypatch this function.
    """
    resolver = dns.resolver.Resolver()
    resolver.lifetime = lifetime
    addresses: list[str] = []
    for record_type in ("A", "AAAA"):
        try:
            answers = resolver.resolve(hostname, record_type)
        except dns.resolver.NoAnswer:
            continue
        except dns.resolver.NXDOMAIN:
            raise DnsResolutionError(f"nxdomain: {hostname}") from None
        except (dns.exception.DNSException, OSError, ValueError) as exc:
            raise DnsResolutionError(f"{type(exc).__name__}: {exc}") from exc
        addresses.extend(answer.to_text() for answer in answers)
    if not addresses:
        raise DnsResolutionError(f"no address records: {hostname}")
    return addresses


def validate_url(url: str, *, settings: VerifySettings | None = None) -> ValidatedTarget:
    """Validate ``url`` against the SSRF guard and resolve its addresses.

    Raises ``SsrfBlockedError`` for security violations and
    ``DnsResolutionError`` when the hostname does not resolve.
    """
    settings = settings or verify_settings()
    try:
        parsed = urlsplit(url)
        raw_host = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise SsrfBlockedError(f"invalid_url: {exc}") from None

    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise SsrfBlockedError(f"scheme_not_allowed: {parsed.scheme or '(none)'}")
    if parsed.username is not None or parsed.password is not None:
        raise SsrfBlockedError("credentials_in_url")
    if not raw_host:
        raise SsrfBlockedError("missing_hostname")
    if port is None:
        port = 443 if scheme == "https" else 80
    if port not in settings.allowed_ports:
        raise SsrfBlockedError(f"port_not_allowed: {port}")

    host = raw_host.rstrip(".").lower()
    if not host:
        raise SsrfBlockedError("missing_hostname")

    address = _parse_address(host)
    if address is not None:
        if not settings.allow_private_addresses and not _address_is_public(address):
            raise SsrfBlockedError(f"ip_not_public: {address}")
        bracketed = f"[{host}]" if ":" in host else host
        return ValidatedTarget(
            url=_rebuild_url(scheme, _netloc(bracketed, port, scheme), parsed),
            scheme=scheme,
            hostname=host,
            port=port,
            netloc=_netloc(bracketed, port, scheme),
            resolved_ips=(str(address),),
            connect_ip=str(address),
        )

    hostname = _normalize_hostname(host)
    records = [ipaddress.ip_address(value) for value in resolve_hostname(hostname)]
    if not records:
        raise DnsResolutionError(f"unparsable records: {hostname}")
    if not settings.allow_private_addresses:
        for record in records:
            if not _address_is_public(record):
                raise SsrfBlockedError(f"resolved_address_not_public: {hostname} -> {record}")
    return ValidatedTarget(
        url=_rebuild_url(scheme, _netloc(hostname, port, scheme), parsed),
        scheme=scheme,
        hostname=hostname,
        port=port,
        netloc=_netloc(hostname, port, scheme),
        resolved_ips=tuple(str(record) for record in records),
        connect_ip=str(records[0]),
    )


def fetch_checked(
    url: str,
    *,
    method: str = "GET",
    headers: Mapping[str, str] | None = None,
    settings: VerifySettings | None = None,
    transport_factory: Callable[[], httpx.BaseTransport] | None = None,
) -> FetchResult:
    """Fetch ``url`` through the SSRF guard with pinned connections.

    Follows redirects manually (re-validating every hop), streams at most
    ``max_body_bytes`` and returns a structured ``FetchResult``. The
    optional ``transport_factory`` lets tests stub the network layer.
    """
    settings = settings or verify_settings()
    started = perf_counter()
    chain: list[RedirectHop] = []
    current = url
    resolved: list[str] = []

    def elapsed() -> int:
        return int((perf_counter() - started) * 1000)

    for _ in range(settings.max_redirects + 1):
        try:
            target = validate_url(current, settings=settings)
        except SsrfBlockedError as exc:
            return FetchResult(
                ok=False,
                error=FetchError.BLOCKED,
                final_url=current,
                redirect_chain=chain,
                redirect_blocked=bool(chain),
                blocked_reason=exc.reason,
                duration_ms=elapsed(),
                resolved_ips=resolved,
            )
        except DnsResolutionError as exc:
            return FetchResult(
                ok=False,
                error=FetchError.DNS_FAILURE,
                final_url=current,
                redirect_chain=chain,
                blocked_reason=str(exc),
                duration_ms=elapsed(),
                resolved_ips=resolved,
            )
        resolved = list(target.resolved_ips)
        transport = transport_factory() if transport_factory is not None else None
        try:
            with SafeHttpClient(target, settings=settings, transport=transport) as client:
                response = client.send(method, headers=headers)
                location = response.headers.get("location")
                if response.status_code in _REDIRECT_STATUSES and location:
                    chain.append(RedirectHop(url=current, status=response.status_code))
                    response.close()
                    current = urljoin(current, location)
                    continue
                return _final_result(
                    response, current, chain, resolved, elapsed(), settings, method
                )
        except httpx.HTTPError as exc:
            error, reason = _classify_transport_error(exc)
            return FetchResult(
                ok=False,
                error=error,
                final_url=current,
                redirect_chain=chain,
                blocked_reason=reason,
                duration_ms=elapsed(),
                resolved_ips=resolved,
            )

    return FetchResult(
        ok=False,
        error=FetchError.TOO_MANY_REDIRECTS,
        final_url=current,
        redirect_chain=chain,
        duration_ms=elapsed(),
        resolved_ips=resolved,
    )


class SafeHttpClient:
    """httpx client bound to one validated target (see module docstring)."""

    def __init__(
        self,
        target: ValidatedTarget,
        *,
        settings: VerifySettings,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._target = target
        self._settings = settings
        self._client = httpx.Client(
            transport=transport if transport is not None else httpx.HTTPTransport(verify=True),
            timeout=httpx.Timeout(
                connect=settings.connect_timeout,
                read=settings.read_timeout,
                write=10.0,
                pool=10.0,
            ),
            follow_redirects=False,
            # Proxies from the environment must not bypass the pinned IP.
            trust_env=False,
        )

    def send(
        self, method: str = "GET", *, headers: Mapping[str, str] | None = None
    ) -> httpx.Response:
        """Send one pinned request and return the streamed response."""
        normalized = method.upper()
        if normalized not in ("GET", "HEAD"):
            raise ValueError(f"only GET and HEAD are allowed, got {method!r}")
        merged: dict[str, str] = dict(headers or {})
        merged.setdefault("Host", self._target.netloc)
        merged.setdefault("User-Agent", self._settings.user_agent)
        request = self._client.build_request(
            normalized,
            self._pinned_url(),
            headers=merged,
            extensions={"sni_hostname": self._target.hostname},
        )
        return self._client.send(request, stream=True)

    def _pinned_url(self) -> str:
        target = self._target
        host = f"[{target.connect_ip}]" if ":" in target.connect_ip else target.connect_ip
        split = urlsplit(target.url)
        return urlunsplit(
            (target.scheme, _netloc(host, target.port, target.scheme), split.path, split.query, "")
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> SafeHttpClient:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def _netloc(host: str, port: int, scheme: str) -> str:
    """``host`` plus an explicit port unless it is the scheme default."""
    default = 443 if scheme == "https" else 80
    return host if port == default else f"{host}:{port}"


def _rebuild_url(scheme: str, netloc: str, parsed: SplitResult) -> str:
    return urlunsplit((scheme, netloc, parsed.path, parsed.query, parsed.fragment))


def _normalize_hostname(host: str) -> str:
    """Lowercase, strip and IDNA-encode a DNS hostname.

    The stdlib ``idna`` codec returns bytes; decode back to an ASCII str
    so every downstream consumer (URL rebuild, Host header, SNI) sees
    plain text.
    """
    try:
        return codecs.encode(host, "idna").decode("ascii")
    except (UnicodeError, ValueError, UnicodeDecodeError) as exc:
        raise SsrfBlockedError(f"invalid_hostname: {host}") from exc


def _parse_address(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """Parse ``host`` as an IP literal (including exotic IPv4 forms).

    Returns ``None`` when ``host`` should be treated as a DNS name.
    Anything bracket-shaped that is not a valid IPv6 literal is rejected
    outright (fail closed).
    """
    if ":" in host:
        try:
            return ipaddress.IPv6Address(host)
        except ipaddress.AddressValueError:
            raise SsrfBlockedError(f"invalid_ipv6_literal: {host}") from None
    try:
        return ipaddress.IPv4Address(host)
    except ipaddress.AddressValueError:
        pass
    exotic = _parse_exotic_ipv4(host)
    if exotic is not None:
        return ipaddress.IPv4Address(exotic)
    return None


def _parse_exotic_ipv4(host: str) -> int | None:
    """BSD ``inet_aton`` semantics: decimal/octal/hex/partial IPv4 forms.

    ``2130706433`` -> 127.0.0.1, ``0x7f000001`` -> 127.0.0.1,
    ``0177.0.0.1`` -> 127.0.0.1, ``127.1`` -> 127.0.0.1. Returns ``None``
    for anything that is not an IPv4-shaped literal (plain hostnames).
    """
    parts = host.split(".")
    if not 1 <= len(parts) <= 4:
        return None
    values: list[int] = []
    for part in parts:
        if not part:
            return None
        if part[:2].lower() == "0x":
            digits = part[2:]
            if not digits or any(char not in string.hexdigits for char in digits):
                return None
            values.append(int(digits, 16))
        elif part[0] == "0" and len(part) > 1:
            if any(char not in "01234567" for char in part):
                return None
            values.append(int(part, 8))
        else:
            if any(char not in string.digits for char in part):
                return None
            values.append(int(part))
    *leading, last = values
    for value in leading:
        if value > 0xFF:
            return None
    # The last part fills all remaining low-order bytes.
    if last >= 1 << (8 * (4 - len(leading))):
        return None
    address = last
    for position, value in enumerate(leading):
        address |= value << (8 * (3 - position))
    return address


def _embedded_ipv4(address: ipaddress.IPv6Address) -> list[ipaddress.IPv4Address]:
    """IPv4 addresses embedded in mapped/6to4/Teredo IPv6 addresses."""
    embedded: list[ipaddress.IPv4Address] = []
    mapped = address.ipv4_mapped
    if mapped is not None:
        embedded.append(mapped)
    packed = address.packed
    if address in _IPV6_6TO4:
        embedded.append(ipaddress.IPv4Address(packed[2:6]))
    if address in _IPV6_TEREDO:
        # The Teredo client's IPv4 address lives in the last 32 bits,
        # stored bitwise-inverted; check both readings (raw and inverted) so
        # a Teredo-wrapped private client is blocked in either encoding.
        client = int.from_bytes(packed[12:16], "big")
        embedded.append(ipaddress.IPv4Address(client ^ 0xFFFF_FFFF))
        embedded.append(ipaddress.IPv4Address(client))
    return embedded


def _address_is_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address):
        if not address.is_global:
            return False
        return all(embedded.is_global for embedded in _embedded_ipv4(address))
    return address.is_global


def _classify_transport_error(exc: httpx.HTTPError) -> tuple[FetchError, str]:
    message = str(exc)
    lowered = message.lower()
    if isinstance(exc, httpx.TimeoutException):
        return FetchError.TIMEOUT, f"timeout: {message}"
    if isinstance(exc, (httpx.ConnectError, httpx.NetworkError)) and any(
        token in lowered for token in ("certificate", "ssl", "tls", "handshake")
    ):
        return FetchError.TLS_ERROR, f"tls: {message}"
    return FetchError.HTTP_ERROR, f"transport: {type(exc).__name__}: {message}"


def _final_result(
    response: httpx.Response,
    url: str,
    chain: list[RedirectHop],
    resolved: list[str],
    duration_ms: int,
    settings: VerifySettings,
    method: str,
) -> FetchResult:
    chain = [*chain, RedirectHop(url=url, status=response.status_code)]
    header_subset = {
        key: value
        for key, value in (
            ("etag", response.headers.get("ETag")),
            ("last_modified", response.headers.get("Last-Modified")),
            ("content_type", response.headers.get("Content-Type")),
            ("server", response.headers.get("Server")),
        )
        if value is not None
    }
    tls_info = _tls_info(response)
    body, too_large = _read_body(
        response, settings.max_body_bytes, is_head=method.upper() == "HEAD"
    )
    content_type = header_subset.get("content_type", "")
    # httpx resolves (and validates) the declared charset, falling back to utf-8.
    charset = response.encoding or "utf-8"
    title = _extract_title(body[: settings.title_bytes], content_type, charset)
    try:
        text = body.decode(charset, errors="replace")
    except LookupError:
        text = body.decode("utf-8", errors="replace")
    error = FetchError.TOO_LARGE if too_large else None
    return FetchResult(
        ok=error is None and 200 <= response.status_code < 400,
        error=error,
        final_url=url,
        redirect_chain=chain,
        status_code=response.status_code,
        headers=header_subset,
        title=title,
        body_sample=text[: settings.sample_bytes],
        tls_info=tls_info,
        duration_ms=duration_ms,
        resolved_ips=resolved,
    )


def _read_body(response: httpx.Response, cap: int, *, is_head: bool) -> tuple[bytes, bool]:
    """Stream at most ``cap`` bytes; returns ``(body, too_large)``."""
    if not is_head:
        declared = response.headers.get("Content-Length")
        if declared is not None and declared.isdigit() and int(declared) > cap:
            response.close()
            return b"", True
    buffer = bytearray()
    for chunk in response.iter_bytes():
        buffer.extend(chunk)
        if len(buffer) > cap:
            response.close()
            return bytes(buffer[:cap]), True
    response.close()
    return bytes(buffer), False


def _tls_info(response: httpx.Response) -> dict[str, Any]:
    """Peer certificate summary from the live network stream, if any."""
    network_stream = response.extensions.get("network_stream")
    if network_stream is None:
        return {}
    ssl_object = network_stream.get_extra_info("ssl_object")
    if ssl_object is None:
        return {}
    try:
        certificate = ssl_object.getpeercert()
    except (ValueError, ssl.SSLError):
        return {}
    if not certificate:
        return {}
    info: dict[str, Any] = {}
    issuer = _format_rdn(certificate.get("issuer"))
    subject = _format_rdn(certificate.get("subject"))
    not_before = _parse_asn1_time(certificate.get("notBefore"))
    not_after = _parse_asn1_time(certificate.get("notAfter"))
    if issuer:
        info["issuer"] = issuer
    if subject:
        info["subject"] = subject
    if not_before is not None:
        info["not_before"] = not_before.isoformat()
    if not_after is not None:
        info["not_after"] = not_after.isoformat()
        info["days_until_expiry"] = (not_after - datetime.now(UTC)).days
    return info


def _format_rdn(rdn_sequence: Any) -> str:
    parts: list[str] = []
    for rdn in rdn_sequence or ():
        for attribute in rdn:
            key, value = attribute
            parts.append(f"{key}={value}")
    return ", ".join(parts)


def _parse_asn1_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.strptime(value, "%b %d %H:%M:%S %Y %Z")
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC)


class _TitleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._in_title = False
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._chunks.append(data)

    def title(self) -> str:
        return " ".join("".join(self._chunks).split())


def _extract_title(head_bytes: bytes, content_type: str, charset: str) -> str | None:
    """Parse ``<title>`` from the head of an HTML document."""
    sniff = head_bytes[:512].lower()
    looks_html = "html" in content_type.lower() or b"<html" in sniff or b"<!doctype html" in sniff
    if not looks_html:
        return None
    try:
        head = head_bytes.decode(charset, errors="replace")
    except LookupError:
        head = head_bytes.decode("utf-8", errors="replace")
    parser = _TitleParser()
    parser.feed(head)
    parser.close()
    title = parser.title()
    return title[:300] or None
