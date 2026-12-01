"""Data-access layer: all SQL lives here; services never build queries."""
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from server.db.models import (ApiKey, AuditEvent, LoginAttempt, RefreshToken, Transaction, User)


class UserRepo:
    def __init__(self, db: Session):
        self.db = db

    def by_username(self, username: str) -> User | None:
        return self.db.scalar(select(User).where(User.username == username))

    def by_id(self, user_id: int) -> User | None:
        return self.db.get(User, user_id)

    def add(self, user: User) -> User:
        self.db.add(user)
        self.db.flush()
        return user

    def delete(self, user: User):
        self.db.delete(user)
        self.db.flush()

    def counts(self) -> dict:
        n = lambda q: self.db.scalar(q) or 0
        return {"users": n(select(func.count(User.id))),
                "mfa_users": n(select(func.count(User.id)).where(User.mfa_blob.is_not(None))),
                "api_keys": n(select(func.count(ApiKey.id)))}


class AttemptRepo:
    def __init__(self, db: Session):
        self.db = db

    def get(self, username: str) -> LoginAttempt | None:
        return self.db.get(LoginAttempt, username)

    def save(self, username: str, fails: int, locked_until: float):
        row = self.get(username) or LoginAttempt(username=username)
        row.fails, row.locked_until = fails, locked_until
        self.db.add(row)
        self.db.flush()

    def clear(self, username: str):
        self.db.execute(delete(LoginAttempt).where(LoginAttempt.username == username))

    def locked_now(self, now: float) -> int:
        return self.db.scalar(select(func.count()).select_from(LoginAttempt).where(LoginAttempt.locked_until > now)) or 0


class TokenRepo:
    def __init__(self, db: Session):
        self.db = db

    def add_refresh(self, rt: RefreshToken):
        self.db.add(rt)
        self.db.flush()

    def refresh_by_hash(self, h: str) -> RefreshToken | None:
        return self.db.scalar(select(RefreshToken).where(RefreshToken.token_hash == h))

    def revoke_family(self, family: str):
        now = datetime.now(timezone.utc)
        for rt in self.db.scalars(select(RefreshToken).where(RefreshToken.family == family,
                                                             RefreshToken.revoked_at.is_(None))):
            rt.revoked_at = now

    def revoke_all(self, user_id: int):
        now = datetime.now(timezone.utc)
        for rt in self.db.scalars(select(RefreshToken).where(RefreshToken.user_id == user_id,
                                                             RefreshToken.revoked_at.is_(None))):
            rt.revoked_at = now

    def add_key(self, k: ApiKey) -> ApiKey:
        self.db.add(k)
        self.db.flush()
        return k

    def keys_for(self, user_id: int) -> list[ApiKey]:
        return list(self.db.scalars(select(ApiKey).where(ApiKey.user_id == user_id).order_by(ApiKey.id)))

    def key_by_hash(self, h: str) -> ApiKey | None:
        return self.db.scalar(select(ApiKey).where(ApiKey.key_hash == h))

    def delete_key(self, user_id: int, key_id: int) -> bool:
        k = self.db.get(ApiKey, key_id)
        if not k or k.user_id != user_id:
            return False
        self.db.delete(k)
        return True


class TransactionRepo:
    def __init__(self, db: Session):
        self.db = db

    def existing_rids(self, user_id: int) -> set[str]:
        return set(self.db.scalars(select(Transaction.rid).where(Transaction.user_id == user_id)))

    def add_many(self, rows: list[Transaction]):
        self.db.add_all(rows)
        self.db.flush()

    def blobs(self, user_id: int) -> list[bytes]:
        return list(self.db.scalars(select(Transaction.blob).where(Transaction.user_id == user_id)))

    def count(self, user_id: int) -> int:
        return self.db.scalar(select(func.count(Transaction.id)).where(Transaction.user_id == user_id)) or 0

    def delete_all(self, user_id: int) -> int:
        return self.db.execute(delete(Transaction).where(Transaction.user_id == user_id)).rowcount


class AuditRepo:
    def __init__(self, db: Session):
        self.db = db

    def log(self, event: str, user_id: int | None = None, username: str | None = None, ip: str | None = None):
        self.db.add(AuditEvent(event=event, user_id=user_id, username=username, ip=ip))
        self.db.flush()

    def recent(self, limit: int = 100, user_id: int | None = None) -> list[AuditEvent]:
        q = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
        if user_id is not None:
            q = q.where(AuditEvent.user_id == user_id)
        return list(self.db.scalars(q))

    def purge_user(self, user_id: int):
        self.db.execute(delete(AuditEvent).where(AuditEvent.user_id == user_id))

    def counts(self) -> dict[str, int]:
        rows = self.db.execute(select(AuditEvent.event, func.count(AuditEvent.id)).group_by(AuditEvent.event))
        return {event: n for event, n in rows}
