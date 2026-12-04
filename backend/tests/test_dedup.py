"""URL canonicalization used for duplicate detection (``normalize_url``).

The normalized form is the identity of a source's homepage: two URLs that
differ only by case, default ports, trailing slashes or tracking parameters
are the same source; ``http`` and ``https``, or ``www.`` and the bare host,
are not.
"""

from __future__ import annotations

import pytest

from app.services.imports import normalize_url

# (raw URL, expected canonical form)
MATRIX: list[tuple[str, str]] = [
    # Uppercase scheme and host collapse to lowercase; the path keeps case.
    ("HTTPS://EXAMPLE.com/Tools/", "https://example.com/Tools"),
    ("HTTP://Example.COM", "http://example.com"),
    # http and https stay distinct.
    ("http://example.com/a/", "http://example.com/a"),
    ("https://example.com/a/", "https://example.com/a"),
    # Trailing slashes are stripped, deeper paths are kept.
    ("https://example.com/", "https://example.com"),
    ("https://example.com/a/b/", "https://example.com/a/b"),
    # Default ports are dropped, explicit ones kept.
    ("http://example.com:80/", "http://example.com"),
    ("https://example.com:443/x", "https://example.com/x"),
    ("https://example.com:8443/", "https://example.com:8443"),
    # Tracking parameters are dropped, the rest sorted by (name, value).
    ("https://example.com/p?b=2&utm_source=x&a=1", "https://example.com/p?a=1&b=2"),
    ("https://example.com/?fbclid=k&gclid=k&ref=r&keep=1", "https://example.com?keep=1"),
    # Fragments are dropped.
    ("https://example.com/p#frag", "https://example.com/p"),
    # ``www.`` is KEPT: www.example.com and example.com may be different sites.
    ("https://www.example.com/", "https://www.example.com"),
    # Userinfo survives (only the host is lowercased).
    ("https://User:Pass@EXAMPLE.com/x", "https://User:Pass@example.com/x"),
    # An IDN host is lowercased in place, never punycoded or rejected.
    ("https://B\u00fccher-Beispiel.test/", "https://b\u00fccher-beispiel.test"),
]


@pytest.mark.parametrize(("raw", "expected"), MATRIX)
def test_normalize_url_matrix(raw: str, expected: str) -> None:
    assert normalize_url(raw) == expected


def test_www_is_never_stripped() -> None:
    """www.example.com and example.com must stay two different sources."""
    assert normalize_url("https://www.example.com/") != normalize_url("https://example.com/")
    assert normalize_url("https://www.example.com/") == normalize_url("https://WWW.Example.com")


def test_unparsable_urls_come_back_stripped_untouched() -> None:
    # A malformed port raises inside urlsplit; the raw value is the identity.
    assert normalize_url("  https://example.com:notaport/x ") == "https://example.com:notaport/x"
    # No scheme or host: nothing to canonicalize.
    assert normalize_url("\tjust some text\n") == "just some text"
