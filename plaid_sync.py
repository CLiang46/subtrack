"""Plaid bank sync (sandbox by default). Requires PLAID_CLIENT_ID and PLAID_SECRET.

Flow: create_sandbox_token() -> sync_transactions(access_token) -> DataFrame for the analyzer.
`post` is injectable so the code is testable offline.
"""
import os
import time

import pandas as pd
import requests

BASE = {"sandbox": "https://sandbox.plaid.com", "production": "https://production.plaid.com"}


class PlaidError(Exception):
    pass


def _post(env: str):
    def post(path: str, body: dict) -> dict:
        r = requests.post(BASE[env] + path, json=body, timeout=30)
        data = r.json()
        if r.status_code != 200:
            raise PlaidError(data.get("error_message", f"HTTP {r.status_code}"))
        return data
    return post


class PlaidClient:
    def __init__(self, client_id=None, secret=None, env="sandbox", post=None):
        self.id = client_id or os.getenv("PLAID_CLIENT_ID")
        self.secret = secret or os.getenv("PLAID_SECRET")
        if not (self.id and self.secret):
            raise PlaidError("Set PLAID_CLIENT_ID and PLAID_SECRET (free sandbox keys at dashboard.plaid.com)")
        self.post = post or _post(env)

    def _auth(self, **kw):
        return {"client_id": self.id, "secret": self.secret, **kw}

    def create_sandbox_token(self, institution_id="ins_109508") -> str:
        pub = self.post("/sandbox/public_token/create", self._auth(
            institution_id=institution_id, initial_products=["transactions"]))["public_token"]
        return self.post("/item/public_token/exchange", self._auth(public_token=pub))["access_token"]

    def sync_transactions(self, access_token: str, retries: int = 5, wait: float = 2.0) -> pd.DataFrame:
        added, cursor = [], ""
        for attempt in range(retries):
            try:
                while True:
                    d = self.post("/transactions/sync", self._auth(access_token=access_token, cursor=cursor))
                    added += d["added"]
                    cursor = d["next_cursor"]
                    if not d["has_more"]:
                        break
                break
            except PlaidError as e:  # sandbox data isn't ready immediately after linking
                if attempt == retries - 1 or "PRODUCT_NOT_READY" not in str(e).upper().replace(" ", "_"):
                    raise
                time.sleep(wait)
        return to_frame(added)


def to_frame(txs: list[dict]) -> pd.DataFrame:
    """Plaid reports money out as positive amounts, which matches SubTrack's convention."""
    rows = [{"date": t["date"], "description": t.get("merchant_name") or t["name"], "amount": t["amount"],
             "category": "Uncategorized"} for t in txs if not t.get("pending") and t["amount"] > 0]
    return pd.DataFrame(rows, columns=["date", "description", "amount", "category"])
