"""RFC 6238 TOTP (Google Authenticator compatible), stdlib only."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP, DIGITS = 30, 6


def generate_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _hotp(secret: str, counter: int, digits: int = DIGITS) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 10**digits
    return str(code).zfill(digits)


def code_at(secret: str, t: float | None = None, digits: int = DIGITS) -> str:
    return _hotp(secret, int((time.time() if t is None else t) // STEP), digits)


def verify(secret: str, code: str, t: float | None = None, window: int = 1, digits: int = DIGITS):
    """Returns the matched time-step counter (for replay protection) or None."""
    code = code.strip().replace(" ", "")
    if len(code) != digits or not code.isdigit():
        return None
    now = int((time.time() if t is None else t) // STEP)
    for c in range(now - window, now + window + 1):
        if hmac.compare_digest(_hotp(secret, c, digits), code):
            return c
    return None


def provisioning_uri(secret: str, username: str, issuer: str = "SubTrack") -> str:
    return (f"otpauth://totp/{quote(issuer)}:{quote(username)}?secret={secret}"
            f"&issuer={quote(issuer)}&algorithm=SHA1&digits={DIGITS}&period={STEP}")
