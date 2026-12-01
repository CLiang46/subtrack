"""Encrypted transaction storage and budget settings."""
import io

import pandas as pd

import crypto
from analysis import load_transactions
from server.db.models import Transaction, User
from server.repositories.repos import TransactionRepo
from server.services.auth import BadRequest
from sqlalchemy.orm import Session


class DataService:
    def __init__(self, db: Session):
        self.db, self.tx = db, TransactionRepo(db)

    @staticmethod
    def parse_csv(raw: bytes) -> pd.DataFrame:
        try:
            return load_transactions(io.BytesIO(raw))
        except Exception as e:
            raise BadRequest(f"Could not read CSV: {e}") from e

    def import_df(self, user: User, dek: bytes, df: pd.DataFrame) -> dict:
        aad, seen, rows = f"tx|{user.id}".encode(), self.tx.existing_rids(user.id), []
        for r in df.itertuples():
            rid = crypto.row_id(dek, r.date.date(), r.description, round(r.amount, 2))
            if rid in seen:
                continue
            seen.add(rid)
            rows.append(Transaction(user_id=user.id, rid=rid, blob=crypto.encrypt(
                dek, {"date": r.date.strftime("%Y-%m-%d"), "description": r.description,
                      "amount": float(r.amount), "category": r.category}, aad)))
        self.tx.add_many(rows)
        return {"imported": len(rows), "duplicates": len(df) - len(rows), "total": self.tx.count(user.id)}

    def load_df(self, user: User, dek: bytes) -> pd.DataFrame:
        aad = f"tx|{user.id}".encode()
        rows = [crypto.decrypt(dek, b, aad) for b in self.tx.blobs(user.id)]
        if not rows:
            return pd.DataFrame(columns=["date", "description", "amount", "category"])
        df = pd.DataFrame(rows)
        df["date"] = pd.to_datetime(df["date"])
        return df.sort_values("date").reset_index(drop=True)

    def get_budget(self, user: User, dek: bytes, default: float = 150.0) -> float:
        if not user.budget_blob:
            return default
        return float(crypto.decrypt(dek, user.budget_blob, f"budget|{user.id}".encode()))

    def set_budget(self, user: User, dek: bytes, value: float):
        user.budget_blob = crypto.encrypt(dek, value, f"budget|{user.id}".encode())
