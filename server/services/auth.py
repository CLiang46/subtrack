"""Authentication, sessions, MFA and API-key business logic."""
import json
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

import crypto
import totp
from server import security
from server.config import Settings
from server.db.models import ApiKey, RefreshToken, User
from server.repositories.repos import AttemptRepo, AuditRepo, TokenRepo, UserRepo
from sqlalchemy.orm import Session

MIN_PASSWORD = 10
MAX_FAILS, BASE_LOCK, MAX_LOCK = 5, 900, 86400
RECOVERY_CODES = 8


class AuthError(Exception):
    status = 401


class MFARequired(AuthError):
    status = 401


class LockedOut(AuthError):
    status = 429

    def __init__(self, seconds: int):
        super().__init__(f"Too many failed attempts. Try again in {max(seconds, 1)} seconds.")
        self.seconds = seconds


class Conflict(AuthError):
    status = 409


class BadRequest(AuthError):
    status = 400


def _aad(user: User, label: str) -> bytes:
    return f"{label}|{user.id}".encode()


class AuthService:
    def __init__(self, db: Session, settings: Settings, ip: str | None = None):
        self.db, self.s, self.ip = db, settings, ip
        self.users, self.attempts = UserRepo(db), AttemptRepo(db)
        self.tokens, self.audit = TokenRepo(db), AuditRepo(db)

    # ---- registration & login ----
    def register(self, username: str, password: str) -> tuple[User, bytes]:
        username = username.strip().lower()
        if len(password) < MIN_PASSWORD:
            raise BadRequest(f"Password must be at least {MIN_PASSWORD} characters")
        if self.users.by_username(username):
            raise Conflict("Username already taken")
        auth_salt, kdf_salt, dek = crypto.new_salt(), crypto.new_salt(), security.new_dek()
        user = self.users.add(User(
            username=username, auth_salt=auth_salt, auth_hash=crypto.hash_password(password, auth_salt),
            kdf_salt=kdf_salt, wrapped_dek=security.seal(crypto.derive_key(password, kdf_salt), dek, b"dek"),
            role="admin" if username in {a.lower() for a in self.s.admin_usernames} else "user"))
        self.audit.log("register", user.id, username, self.ip)
        return user, dek

    def _check_lock(self, username: str, now: float):
        a = self.attempts.get(username)
        if a and a.locked_until > now:
            raise LockedOut(int(a.locked_until - now) + 1)

    def _fail(self, username: str, user: User | None, now: float, reason: str):
        a = self.attempts.get(username)
        fails = (a.fails if a else 0) + 1
        locked = now + min(BASE_LOCK * 2 ** (fails - MAX_FAILS), MAX_LOCK) if fails >= MAX_FAILS else 0
        self.attempts.save(username, fails, locked)
        self.audit.log("account_locked" if locked else reason, user.id if user else None, username, self.ip)
        self.db.commit()  # persist before raising, otherwise the request rollback would erase the failure

    def login(self, username: str, password: str, otp: str | None = None,
              now: float | None = None) -> tuple[User, bytes]:
        username, now = username.strip().lower(), time.time() if now is None else now
        self._check_lock(username, now)
        user = self.users.by_username(username)
        if user is None:  # equal work either way so timing doesn't reveal which usernames exist
            crypto.hash_password(password, b"\0" * crypto.SALT_BYTES)
        if user is None or not crypto.verify_password(password, user.auth_salt, user.auth_hash):
            self._fail(username, user, now, "login_failed")
            raise AuthError("Invalid username or password")
        dek = security.unseal(crypto.derive_key(password, user.kdf_salt), user.wrapped_dek, b"dek")
        if user.mfa_blob:
            if not otp:
                raise MFARequired("Enter your authentication code")
            if not self._second_factor_ok(user, dek, otp, now):
                self._fail(username, user, now, "mfa_failed")
                raise AuthError("Invalid authentication code")
        self.attempts.clear(username)
        self.audit.log("login_ok", user.id, username, self.ip)
        return user, dek

    def _second_factor_ok(self, user: User, dek: bytes, code: str, now: float) -> bool:
        state = crypto.decrypt(dek, user.mfa_blob, _aad(user, "mfa"))
        counter = totp.verify(state["secret"], code, now)
        if counter is not None and counter > state["last"]:  # replay protection
            state["last"] = counter
            user.mfa_blob = crypto.encrypt(dek, state, _aad(user, "mfa"))
            return True
        hashes = list(user.recovery_hashes or [])
        h = crypto.hash_token(code.strip().lower())
        if h in hashes:
            hashes.remove(h)
            user.recovery_hashes = hashes
            self.audit.log("recovery_code_used", user.id, user.username, self.ip)
            return True
        return False

    # ---- sessions ----
    def issue_session(self, user: User, dek: bytes, family: str | None = None) -> tuple[str, str]:
        refresh = security.opaque_token("rt_")
        self.tokens.add_refresh(RefreshToken(
            user_id=user.id, family=family or uuid.uuid4().hex, token_hash=security.sha256(refresh),
            wrapped_dek=security.seal(security.token_key(refresh), dek, b"rt"),
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=self.s.refresh_ttl_seconds)))
        access = security.make_access_token(self.s.resolved_secret(), user.id, user.username, user.role, dek,
                                            self.s.access_ttl_seconds)
        return access, refresh

    def refresh(self, token: str) -> tuple[User, str, str]:
        rt = self.tokens.refresh_by_hash(security.sha256(token))
        if rt is None:
            raise AuthError("Invalid refresh token")
        if rt.revoked_at is not None:  # a rotated token being replayed means it was stolen: kill the family
            self.tokens.revoke_family(rt.family)
            self.audit.log("refresh_reuse_detected", rt.user_id, None, self.ip)
            self.db.commit()
            raise AuthError("Session revoked")
        if rt.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
            raise AuthError("Session expired")
        user = self.users.by_id(rt.user_id)
        dek = security.unseal(security.token_key(token), rt.wrapped_dek, b"rt")
        rt.revoked_at = datetime.now(timezone.utc)  # rotate
        access, new_refresh = self.issue_session(user, dek, rt.family)
        return user, access, new_refresh

    def logout(self, token: str | None):
        rt = self.tokens.refresh_by_hash(security.sha256(token)) if token else None
        if rt:
            self.tokens.revoke_family(rt.family)
            self.audit.log("logout", rt.user_id, None, self.ip)

    # ---- account management ----
    def _verify(self, user: User, password: str):
        if not crypto.verify_password(password, user.auth_salt, user.auth_hash):
            raise AuthError("Incorrect password")

    def change_password(self, user: User, dek: bytes, old: str, new: str):
        self._verify(user, old)
        if len(new) < MIN_PASSWORD:
            raise BadRequest(f"Password must be at least {MIN_PASSWORD} characters")
        user.auth_salt, user.kdf_salt = crypto.new_salt(), crypto.new_salt()
        user.auth_hash = crypto.hash_password(new, user.auth_salt)
        user.wrapped_dek = security.seal(crypto.derive_key(new, user.kdf_salt), dek, b"dek")
        self.tokens.revoke_all(user.id)
        self.audit.log("password_changed", user.id, user.username, self.ip)

    def mfa_begin(self, user: User) -> tuple[str, str]:
        if user.mfa_blob:
            raise Conflict("2FA is already enabled")
        secret = totp.generate_secret()
        return secret, totp.provisioning_uri(secret, user.username)

    def mfa_enable(self, user: User, dek: bytes, secret: str, code: str, now: float | None = None) -> list[str]:
        counter = totp.verify(secret, code, now)
        if counter is None:
            raise BadRequest("That code didn't match - check your authenticator app")
        codes = [secrets.token_hex(5) for _ in range(RECOVERY_CODES)]
        user.mfa_blob = crypto.encrypt(dek, {"secret": secret, "last": counter}, _aad(user, "mfa"))
        user.recovery_hashes = [crypto.hash_token(c) for c in codes]
        self.audit.log("mfa_enabled", user.id, user.username, self.ip)
        return codes

    def mfa_disable(self, user: User, password: str):
        self._verify(user, password)
        user.mfa_blob, user.recovery_hashes = None, None
        self.audit.log("mfa_disabled", user.id, user.username, self.ip)

    def create_api_key(self, user: User, dek: bytes, name: str) -> tuple[ApiKey, str]:
        raw = security.opaque_token("sk_")
        key = self.tokens.add_key(ApiKey(
            user_id=user.id, name=name[:64] or "key", prefix=raw[:8], key_hash=security.sha256(raw),
            wrapped_dek=security.seal(security.token_key(raw), dek, b"ak")))
        self.audit.log("api_key_created", user.id, user.username, self.ip)
        return key, raw

    def authenticate_api_key(self, raw: str) -> tuple[User, bytes] | None:
        key = self.tokens.key_by_hash(security.sha256(raw))
        if key is None:
            return None
        key.last_used_at = datetime.now(timezone.utc)
        return self.users.by_id(key.user_id), security.unseal(security.token_key(raw), key.wrapped_dek, b"ak")

    def delete_account(self, user: User, password: str):
        self._verify(user, password)
        self.audit.log("account_deleted", None, None, self.ip)
        self.users.delete(user)
