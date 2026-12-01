"""Token and key-management primitives.

Key design (zero-knowledge at rest):
  * Each user has a random 256-bit data key (DEK). It is stored only *wrapped* (AES-GCM) by a key derived
    from the password, so changing a password just re-wraps the DEK.
  * An access token is a short-lived JWT. The DEK rides inside it, sealed with the server secret, so the
    server stays stateless between requests but a leaked database alone can never decrypt user data.
  * Refresh tokens and API keys are opaque random strings; the database stores only their SHA-256 hash and
    a copy of the DEK wrapped with a key derived from the token itself. Only the token holder can unwrap it.
"""
import hashlib
import hmac
import os
import secrets
import time
import uuid

import jwt
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ALGO = "HS256"


class TokenError(Exception):
    pass


def new_dek() -> bytes:
    return os.urandom(32)


def seal(key: bytes, data: bytes, aad: bytes = b"") -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, aad)


def unseal(key: bytes, blob: bytes, aad: bytes = b"") -> bytes:
    try:
        return AESGCM(key).decrypt(blob[:12], blob[12:], aad)
    except (InvalidTag, ValueError) as e:
        raise TokenError("cannot unwrap key") from e


def _hkdf(secret: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(secret)


def token_key(token: str) -> bytes:
    """Key derived from an opaque token; used to wrap the DEK for that token."""
    return _hkdf(token.encode(), b"subtrack-token-wrap")


def server_key(secret: bytes) -> bytes:
    return _hkdf(secret, b"subtrack-access-dek")


def opaque_token(prefix: str = "") -> str:
    return prefix + secrets.token_urlsafe(32)


def sha256(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def constant_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)


def make_access_token(secret: bytes, user_id: int, username: str, role: str, dek: bytes, ttl: int,
                      now: float | None = None) -> str:
    now = int(time.time() if now is None else now)
    claims = {"sub": str(user_id), "usr": username, "role": role, "iat": now, "exp": now + ttl,
              "jti": uuid.uuid4().hex, "dk": seal(server_key(secret), dek, str(user_id).encode()).hex()}
    return jwt.encode(claims, secret, algorithm=ALGO)


def read_access_token(secret: bytes, token: str) -> dict:
    try:
        c = jwt.decode(token, secret, algorithms=[ALGO], options={"require": ["exp", "sub", "dk"]})
        c["dek"] = unseal(server_key(secret), bytes.fromhex(c["dk"]), c["sub"].encode())
        return c
    except (jwt.PyJWTError, TokenError, ValueError) as e:
        raise TokenError("invalid or expired token") from e
