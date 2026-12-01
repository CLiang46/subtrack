"""Cryptographic primitives (zero-knowledge design).

- Password verification: scrypt hash with a per-user random salt, constant-time compare.
- Data encryption: a 256-bit key derived from the password with scrypt and a *separate*
  salt, so the stored verifier can't be used to decrypt data. AES-256-GCM provides
  confidentiality + integrity. The derived key lives only in the user's session memory.
- Row de-duplication uses HMAC-SHA256 so duplicates are detectable without
  revealing the plaintext.
"""
import hashlib
import hmac
import json
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)
SALT_BYTES, NONCE_BYTES = 16, 12


class DecryptionError(Exception):
    pass


def new_salt() -> bytes:
    return os.urandom(SALT_BYTES)


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt + b"auth", **SCRYPT)


def verify_password(password: str, salt: bytes, expected: bytes) -> bool:
    return hmac.compare_digest(hash_password(password, salt), expected)


def derive_key(password: str, kdf_salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=kdf_salt + b"enc", **SCRYPT)


def encrypt(key: bytes, obj, aad: bytes = b"") -> bytes:
    """Encrypt a JSON-serializable object. Output: nonce || ciphertext+tag."""
    nonce = os.urandom(NONCE_BYTES)
    return nonce + AESGCM(key).encrypt(nonce, json.dumps(obj).encode(), aad)


def decrypt(key: bytes, blob: bytes, aad: bytes = b""):
    try:
        return json.loads(AESGCM(key).decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], aad))
    except (InvalidTag, ValueError) as e:
        raise DecryptionError("wrong key or tampered data") from e


def row_id(key: bytes, *parts) -> str:
    """Deterministic keyed fingerprint for de-duplication."""
    mac_key = hashlib.sha256(key + b"dedupe").digest()
    return hmac.new(mac_key, "|".join(map(str, parts)).encode(), hashlib.sha256).hexdigest()


VAULT_MAGIC, VAULT_ITER = b"SV1", 210_000


def vault_seal(passphrase: str, text: str) -> bytes:
    """Same format the browser produces (vault_component/vaultcrypto.js)."""
    salt, nonce = os.urandom(16), os.urandom(NONCE_BYTES)
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode(), salt, VAULT_ITER, 32)
    return VAULT_MAGIC + salt + nonce + AESGCM(key).encrypt(nonce, text.encode(), None)


def vault_open(passphrase: str, blob: bytes) -> str:
    if len(blob) < 47 or blob[:3] != VAULT_MAGIC:
        raise DecryptionError("not a SubTrack vault")
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode(), blob[3:19], VAULT_ITER, 32)
    try:
        return AESGCM(key).decrypt(blob[19:31], blob[31:], None).decode()
    except InvalidTag as e:
        raise DecryptionError("wrong passphrase or corrupted vault") from e


def hash_token(token: str) -> str:
    """API tokens are stored only as SHA-256 hashes (tokens are high-entropy)."""
    return hashlib.sha256(token.encode()).hexdigest()
