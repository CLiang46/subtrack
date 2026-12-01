"""Encrypted multi-user SQLite storage. The database never holds plaintext
transactions, budgets, or encryption keys."""
import json
import secrets
import sqlite3
import time

import pandas as pd

import crypto
import totp

DB = "subtrack.db"
MIN_PASSWORD = 10
MAX_FAILS, BASE_LOCK, MAX_LOCK = 5, 900, 86400  # lock 15 min after 5 failures, doubling each further failure
RECOVERY_CODES = 8


class AuthError(Exception):
    pass


class MFARequired(AuthError):
    pass


class LockedOut(AuthError):
    def __init__(self, seconds: int):
        super().__init__(f"Too many failed attempts. Try again in {max(seconds, 1)} seconds.")
        self.seconds = seconds


def _conn(path=DB):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, auth_salt BLOB, auth_hash BLOB,"
              " kdf_salt BLOB, token_hash TEXT, mfa_blob BLOB, recovery TEXT)")
    cols = {r[1] for r in c.execute("PRAGMA table_info(users)")}
    for col, typ in (("mfa_blob", "BLOB"), ("recovery", "TEXT")):
        if col not in cols:
            c.execute(f"ALTER TABLE users ADD COLUMN {col} {typ}")
    c.execute("CREATE TABLE IF NOT EXISTS tx (username TEXT, rid TEXT, blob BLOB, PRIMARY KEY (username, rid))")
    c.execute("CREATE TABLE IF NOT EXISTS settings (username TEXT PRIMARY KEY, blob BLOB)")
    c.execute("CREATE TABLE IF NOT EXISTS attempts (username TEXT PRIMARY KEY, fails INTEGER, locked_until REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS vault (username TEXT PRIMARY KEY, blob BLOB)")
    c.execute("CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, username TEXT,"
              " event TEXT)")
    return c


def _log(c, username: str, event: str, now: float | None = None):
    """Security audit trail. Stores event names only - never passwords, codes, or tokens."""
    c.execute("INSERT INTO audit (ts, username, event) VALUES (?,?,?)",
              (time.time() if now is None else now, username, event))


def audit_log(username: str | None = None, limit: int = 100, path=DB) -> list[dict]:
    q, args = "SELECT ts, username, event FROM audit", []
    if username:
        q, args = q + " WHERE username=?", [username]
    with _conn(path) as c:
        rows = c.execute(q + " ORDER BY id DESC LIMIT ?", args + [limit]).fetchall()
    return [{"ts": r[0], "username": r[1], "event": r[2]} for r in rows]


def admin_stats(path=DB) -> dict:
    """Aggregate, non-sensitive metrics for an operator dashboard."""
    with _conn(path) as c:
        n = lambda sql: c.execute(sql).fetchone()[0]
        events = dict(c.execute("SELECT event, COUNT(*) FROM audit GROUP BY event").fetchall())
        return {
            "users": n("SELECT COUNT(*) FROM users"),
            "mfa_users": n("SELECT COUNT(*) FROM users WHERE mfa_blob IS NOT NULL"),
            "api_users": n("SELECT COUNT(*) FROM users WHERE token_hash IS NOT NULL"),
            "locked_now": n(f"SELECT COUNT(*) FROM attempts WHERE locked_until > {time.time()}"),
            "events": events,
        }


def register(username: str, password: str, path=DB) -> bytes:
    username = username.strip().lower()
    if not username or len(password) < MIN_PASSWORD:
        raise AuthError(f"Username required and password must be at least {MIN_PASSWORD} characters")
    auth_salt, kdf_salt = crypto.new_salt(), crypto.new_salt()
    try:
        with _conn(path) as c:
            c.execute("INSERT INTO users (username, auth_salt, auth_hash, kdf_salt) VALUES (?,?,?,?)",
                      (username, auth_salt, crypto.hash_password(password, auth_salt), kdf_salt))
            _log(c, username, "register")
    except sqlite3.IntegrityError:
        raise AuthError("Username already taken")
    return crypto.derive_key(password, kdf_salt)


def _check_lock(c, username, now):
    row = c.execute("SELECT locked_until FROM attempts WHERE username=?", (username,)).fetchone()
    if row and row[0] > now:
        raise LockedOut(int(row[0] - now) + 1)


def _record_failure(c, username, now):
    row = c.execute("SELECT fails FROM attempts WHERE username=?", (username,)).fetchone()
    fails = (row[0] if row else 0) + 1
    locked = now + min(BASE_LOCK * 2 ** (fails - MAX_FAILS), MAX_LOCK) if fails >= MAX_FAILS else 0
    c.execute("INSERT OR REPLACE INTO attempts VALUES (?,?,?)", (username, fails, locked))
    _log(c, username, "login_failed" if not locked else "account_locked", now)
    c.commit()


def _second_factor_ok(c, username, key, mfa_blob, recovery_json, code, now) -> bool:
    """Accepts a fresh TOTP code (replay-protected) or a single-use recovery code."""
    state = crypto.decrypt(key, mfa_blob, aad=f"mfa|{username}".encode())
    counter = totp.verify(state["secret"], code, now)
    if counter is not None and counter > state["last"]:
        state["last"] = counter
        c.execute("UPDATE users SET mfa_blob=? WHERE username=?",
                  (crypto.encrypt(key, state, aad=f"mfa|{username}".encode()), username))
        return True
    hashes = json.loads(recovery_json or "[]")
    h = crypto.hash_token(code.strip().lower())
    if h in hashes:
        hashes.remove(h)
        c.execute("UPDATE users SET recovery=? WHERE username=?", (json.dumps(hashes), username))
        return True
    return False


def login(username: str, password: str, otp: str | None = None, path=DB, now: float | None = None) -> bytes:
    """Returns the data-encryption key. Enforces lockout; raises MFARequired if a code is needed."""
    username, now = username.strip().lower(), time.time() if now is None else now
    c = _conn(path)
    try:
        _check_lock(c, username, now)
        row = c.execute("SELECT auth_salt, auth_hash, kdf_salt, mfa_blob, recovery FROM users WHERE username=?",
                        (username,)).fetchone()
        if row is None:  # do equal work so timing doesn't reveal which usernames exist
            crypto.hash_password(password, b"\0" * crypto.SALT_BYTES)
        if row is None or not crypto.verify_password(password, row[0], row[1]):
            _record_failure(c, username, now)
            raise AuthError("Invalid username or password")
        key = crypto.derive_key(password, row[2])
        if row[3]:
            if not otp:
                raise MFARequired("Enter your authentication code")
            if not _second_factor_ok(c, username, key, row[3], row[4], otp, now):
                _record_failure(c, username, now)
                raise AuthError("Invalid authentication code")
        c.execute("DELETE FROM attempts WHERE username=?", (username,))
        _log(c, username, "login_ok", now)
        c.commit()
        return key
    finally:
        c.close()


def mfa_enabled(username: str, path=DB) -> bool:
    with _conn(path) as c:
        row = c.execute("SELECT mfa_blob FROM users WHERE username=?", (username,)).fetchone()
    return bool(row and row[0])


def enable_mfa(username: str, key: bytes, secret: str, code: str, path=DB, now: float | None = None) -> list[str]:
    """Confirms a code from the authenticator app, then enables MFA. Returns one-time recovery codes."""
    counter = totp.verify(secret, code, now)
    if counter is None:
        raise AuthError("That code didn't match - check your authenticator app and try again")
    codes = [secrets.token_hex(5) for _ in range(RECOVERY_CODES)]
    with _conn(path) as c:
        c.execute("UPDATE users SET mfa_blob=?, recovery=? WHERE username=?",
                  (crypto.encrypt(key, {"secret": secret, "last": counter}, aad=f"mfa|{username}".encode()),
                   json.dumps([crypto.hash_token(x) for x in codes]), username))
        _log(c, username, "mfa_enabled")
    return codes


def disable_mfa(username: str, path=DB):
    with _conn(path) as c:
        c.execute("UPDATE users SET mfa_blob=NULL, recovery=NULL WHERE username=?", (username,))
        _log(c, username, "mfa_disabled")


def save_vault(username: str, blob: bytes, path=DB):
    """Stores a client-side-encrypted blob verbatim; the server never holds its key."""
    with _conn(path) as c:
        c.execute("INSERT OR REPLACE INTO vault VALUES (?,?)", (username, blob))


def load_vault(username: str, path=DB) -> bytes | None:
    with _conn(path) as c:
        row = c.execute("SELECT blob FROM vault WHERE username=?", (username,)).fetchone()
    return row[0] if row else None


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
        for t in ("tx", "settings", "users", "attempts", "vault", "audit"):
            c.execute(f"DELETE FROM {t} WHERE username=?", (username,))


def issue_api_token(username: str, path=DB) -> str:
    """Returns the token once; only its SHA-256 hash is stored."""
    token = secrets.token_urlsafe(32)
    with _conn(path) as c:
        c.execute("UPDATE users SET token_hash=? WHERE username=?", (crypto.hash_token(token), username))
        _log(c, username, "api_token_issued")
    return token


def user_for_token(token: str, path=DB):
    with _conn(path) as c:
        row = c.execute("SELECT username FROM users WHERE token_hash=?", (crypto.hash_token(token),)).fetchone()
    return row[0] if row else None
