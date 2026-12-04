"""TOTP (RFC 6238) helpers on top of ``pyotp``."""

from __future__ import annotations

import pyotp

ISSUER = "OpenINT Hub"
CODE_LENGTH = 6
# Accept the previous and the next 30-second step (clock skew).
VALID_WINDOW = 1


def generate_totp_secret() -> str:
    """A new random base32 secret (160 bits)."""
    return pyotp.random_base32()


def totp_provisioning_uri(secret: str, account_name: str) -> str:
    """``otpauth://`` URL for authenticator apps (QR code payload)."""
    return pyotp.TOTP(secret).provisioning_uri(name=account_name, issuer_name=ISSUER)


def verify_totp(secret: str, code: str | None) -> bool:
    """``True`` when ``code`` is a valid current code for ``secret``."""
    if not code or len(code) != CODE_LENGTH or not code.isdigit():
        return False
    return bool(pyotp.TOTP(secret).verify(code, valid_window=VALID_WINDOW))
