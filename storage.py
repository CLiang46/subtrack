"""Encrypted multi-user SQLite storage. The database never holds plaintext
transactions, budgets, or encryption keys."""
import secrets
import sqlite3

import pandas as pd

import crypto

DB = "subtrack.db"
MIN_PASSWORD = 10


class AuthError(Exception):
    pass


def _conn(path=DB):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, auth_salt BLOB, auth_hash BLOB,"
              " kdf_salt BLOB, token_hash TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS tx (username TEXT, rid TEXT, blob BLOB, PRIMARY KEY (username, rid))")
    c.execute("CREATE TABLE IF NOT EXISTS settings (username TEXT PRIMARY KEY, blob BLOB)")
    return c


def register(username: str, password: str, path=DB) -> bytes:
    username = username.strip().lower()
    if not username or len(password) < MIN_PASSWORD:
        raise AuthError(f"Username required and password must be at least {MIN_PASSWORD} characters")
    auth_salt, kdf_salt = crypto.new_salt(), crypto.new_salt()
    try:
        with _conn(path) as c:
            c.execute("INSERT INTO users VALUES (?,?,?,?,NULL)",
                      (username, auth_salt, crypto.hash_password(password, auth_salt), kdf_salt))
    except sqlite3.IntegrityError:
        raise AuthError("Username already taken")
    return crypto.derive_key(password, kdf_salt)


def login(username: str, password: str, path=DB) -> bytes:
    """Returns the data-encryption key on success."""
    username = username.strip().lower()
    with _conn(path) as c:
        row = c.execute("SELECT auth_salt, auth_hash, kdf_salt FROM users WHERE username=?", (username,)).fetchone()
    if row is None:  # still do the work to avoid a username-enumeration timing signal
        crypto.hash_password(password, b"\0" * crypto.SALT_BYTES)
        raise AuthError("Invalid username or password")
    if not crypto.verify_password(password, row[0], row[1]):
        raise AuthError("Invalid username or password")
    return crypto.derive_key(password, row[2])


def save_transactions(username: str, key: bytes, df: pd.DataFrame, path=DB) -> int:
    """Encrypt and insert new rows, ignoring duplicates. Returns number added."""
    with _conn(path) as c:
        before = c.total_changes
        for d, n, a, cat in zip(df["date"], df["description"], df["amount"], df["category"]):
            rec = {"date": d.strftime("%Y-%m-%d"), "description": n, "amount": float(a), "category": cat}
            rid = crypto.row_id(key, rec["date"], n, a)
            c.execute("INSERT OR IGNORE INTO tx VALUES (?,?,?)",
                      (username, rid, crypto.encrypt(key, rec, aad=f"{username}|{rid}".encode())))
        return c.total_changes - before


def load_history(username: str, key: bytes, path=DB) -> pd.DataFrame:
    with _conn(path) as c:
        rows = c.execute("SELECT rid, blob FROM tx WHERE username=?", (username,)).fetchall()
    recs = [crypto.decrypt(key, blob, aad=f"{username}|{rid}".encode()) for rid, blob in rows]
    df = pd.DataFrame(recs, columns=["date", "description", "amount", "category"])
    df["date"] = pd.to_datetime(df["date"])
    return df.sort_values("date").reset_index(drop=True)


def set_budget(username: str, key: bytes, value: float, path=DB):
    with _conn(path) as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES (?,?)",
                  (username, crypto.encrypt(key, {"budget": value}, aad=username.encode())))


def get_budget(username: str, key: bytes, path=DB, default=150.0) -> float:
    with _conn(path) as c:
        row = c.execute("SELECT blob FROM settings WHERE username=?", (username,)).fetchone()
    return crypto.decrypt(key, row[0], aad=username.encode())["budget"] if row else default


def delete_account(username: str, path=DB):
    """Right-to-erasure: removes all of a user's data."""
    with _conn(path) as c:
        for t in ("tx", "settings", "users"):
            c.execute(f"DELETE FROM {t} WHERE username=?", (username,))


def issue_api_token(username: str, path=DB) -> str:
    """Returns the token once; only its SHA-256 hash is stored."""
    token = secrets.token_urlsafe(32)
    with _conn(path) as c:
        c.execute("UPDATE users SET token_hash=? WHERE username=?", (crypto.hash_token(token), username))
    return token


def user_for_token(token: str, path=DB):
    with _conn(path) as c:
        row = c.execute("SELECT username FROM users WHERE token_hash=?", (crypto.hash_token(token),)).fetchone()
    return row[0] if row else None
