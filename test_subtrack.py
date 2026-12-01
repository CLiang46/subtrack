import io

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import storage
from analysis import (detect_anomalies, detect_subscriptions, forecast_spend, health_score,
                      load_transactions, savings_insights, simulate_cancellations, upcoming_renewals)
from api import app
from categorizer import categorize, normalize_merchant


def csv(rows):
    return io.StringIO("date,description,amount\n" + "\n".join(rows))


def monthly(name, amt, n=5, start=1):
    return [f"2026-{m:02d}-05,{name},{amt}" for m in range(start, start + n)]


def test_normalize_and_categorize():
    assert normalize_merchant("Netflix.com 8004 CA") == "NETFLIX"
    assert normalize_merchant("SQ *Blue Bottle 1234") == "BLUE BOTTLE"
    assert categorize("NETFLIX") == "Streaming"
    assert categorize("UBER EATS") == "Dining"


def test_detects_monthly_ignores_noise():
    rows = monthly("netflix", 15.49) + ["2026-01-10,cafe,4.5", "2026-02-20,cafe,9", "2026-04-02,cafe,3"]
    subs = detect_subscriptions(load_transactions(csv(rows)))
    assert list(subs["merchant"]) == ["NETFLIX"]
    assert subs.loc[0, "annual_cost"] == pytest.approx(185.88)


def test_unstable_amount_rejected():
    rows = [f"2026-{m:02d}-05,power,{a}" for m, a in zip(range(1, 5), [50, 90, 20, 70])]
    assert detect_subscriptions(load_transactions(csv(rows))).empty


def test_price_hike_detected():
    rows = monthly("hulu", 10, 4) + ["2026-05-05,hulu,13"]
    s = detect_subscriptions(load_transactions(csv(rows)))
    assert s.loc[0, "price_hike_pct"] == 30.0
    assert any(t["type"] == "Price hike" for t in savings_insights(s, "2026-05-20"))


def test_missing_columns():
    with pytest.raises(ValueError):
        load_transactions(io.StringIO("date,amount\n2026-01-01,5"))


def test_cancelled_flagged_and_excluded_from_forecast():
    s = detect_subscriptions(load_transactions(csv(monthly("hulu", 12, 4))))
    assert any(t["type"] == "Possibly cancelled" for t in savings_insights(s, "2026-09-01"))
    assert forecast_spend(s, "2026-09-01").empty


def test_renewals_and_forecast():
    s = detect_subscriptions(load_transactions(csv(monthly("hulu", 12, 5))))
    ren = upcoming_renewals(s, "2026-05-20", 30)
    assert len(ren) == 1 and ren.loc[0, "days_until"] <= 30
    assert len(forecast_spend(s, "2026-05-20", 12)) >= 12


def test_anomaly_detected():
    rows = [f"2026-01-{d:02d},WHOLE FOODS {d}0,{30 + d % 5}" for d in range(1, 15)] + ["2026-02-01,WHOLE FOODS 999,500"]
    df = load_transactions(csv(rows))
    an = detect_anomalies(df, detect_subscriptions(df))
    assert list(an["amount"]) == [500.0]


def test_simulator_and_score():
    s = detect_subscriptions(load_transactions(csv(monthly("hulu", 10, 5))))
    assert simulate_cancellations(s, ["HULU"])["annual"] == 120.0
    df = load_transactions(csv(monthly("hulu", 10, 5)))
    assert 0 <= health_score(df, s, []) <= 100


import crypto
import storage


@pytest.fixture
def db(tmp_path):
    return str(tmp_path / "t.db")


def test_crypto_roundtrip_and_tamper():
    key = crypto.derive_key("correct horse", crypto.new_salt())
    blob = crypto.encrypt(key, {"a": 1}, aad=b"x")
    assert crypto.decrypt(key, blob, aad=b"x") == {"a": 1}
    assert crypto.encrypt(key, {"a": 1}) != crypto.encrypt(key, {"a": 1})  # random nonce
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt(key, blob, aad=b"other")  # wrong context
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt(key, blob[:-1] + bytes([blob[-1] ^ 1]), aad=b"x")  # tampered
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt(crypto.derive_key("nope", crypto.new_salt()), blob, aad=b"x")


def test_password_hashing():
    salt = crypto.new_salt()
    h = crypto.hash_password("hunter2hunter2", salt)
    assert crypto.verify_password("hunter2hunter2", salt, h)
    assert not crypto.verify_password("hunter3hunter3", salt, h)
    assert h != crypto.hash_password("hunter2hunter2", crypto.new_salt())  # salted
    assert crypto.derive_key("hunter2hunter2", salt) != h  # auth hash can't decrypt data


def test_register_login_and_validation(db):
    key = storage.register("Alice", "a-long-password", db)
    assert storage.login("alice", "a-long-password", path=db) == key
    with pytest.raises(storage.AuthError):
        storage.login("alice", "wrong-password!", path=db)
    with pytest.raises(storage.AuthError):
        storage.login("nobody", "a-long-password", path=db)
    with pytest.raises(storage.AuthError):
        storage.register("alice", "another-password", db)
    with pytest.raises(storage.AuthError):
        storage.register("bob", "short", db)


def test_storage_encrypted_deduped_and_isolated(db):
    ka = storage.register("alice", "a-long-password", db)
    kb = storage.register("bob", "b-long-password", db)
    df = load_transactions(csv(monthly("hulu", 10, 3)))
    assert storage.save_transactions("alice", ka, df, db) == 3
    assert storage.save_transactions("alice", ka, df, db) == 0
    assert len(storage.load_history("alice", ka, db)) == 3
    assert storage.load_history("bob", kb, db).empty
    storage.set_budget("alice", ka, 99, db)
    assert storage.get_budget("alice", ka, db) == 99
    with pytest.raises(crypto.DecryptionError):
        storage.load_history("alice", kb, db)  # other user's key fails
    raw = open(db, "rb").read()
    assert b"HULU" not in raw and b"hulu" not in raw  # no plaintext on disk


def test_delete_account(db):
    k = storage.register("alice", "a-long-password", db)
    storage.save_transactions("alice", k, load_transactions(csv(monthly("hulu", 10, 3))), db)
    storage.delete_account("alice", db)
    assert storage.load_history("alice", k, db).empty
    with pytest.raises(storage.AuthError):
        storage.login("alice", "a-long-password", path=db)


def test_api_requires_token(db, monkeypatch):
    storage.register("alice", "a-long-password", db)
    token = storage.issue_api_token("alice", db)
    assert storage.user_for_token(token, db) == "alice"
    assert storage.user_for_token("bogus", db) is None
    monkeypatch.setattr(storage, "user_for_token", lambda t: "alice" if t == token else None)
    client = TestClient(app)
    files = {"file": ("t.csv", "\n".join(["date,description,amount"] + monthly("hulu", 10, 5)))}
    assert client.post("/analyze", files=files).status_code == 401
    assert client.post("/analyze", files=files, headers={"Authorization": "Bearer bogus"}).status_code == 401
    r = client.post("/analyze", files=files, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and r.json()["subscriptions"][0]["merchant"] == "HULU"
    bad = {"file": ("t.csv", "a,b\n1,2")}
    assert client.post("/analyze", files=bad, headers={"Authorization": f"Bearer {token}"}).status_code == 422


# ---- rate limiting, lockout, MFA, vault ----
import base64

import totp
from ratelimit import RateLimiter

PW = "a-long-password"


def test_rate_limiter_window():
    rl = RateLimiter(limit=3, window=60)
    assert [rl.allow("ip", now=t) for t in (0, 1, 2, 3)] == [True, True, True, False]
    assert rl.is_limited("ip", now=10) and rl.retry_after("ip", now=10) == 51
    assert rl.allow("ip", now=61)  # oldest hit expired
    assert rl.allow("other", now=3)  # keys are independent


def test_api_rate_limits(db, monkeypatch):
    import api
    monkeypatch.setattr(api, "REQUESTS", RateLimiter(3, 60))
    monkeypatch.setattr(api, "AUTH_FAILURES", RateLimiter(2, 60))
    monkeypatch.setattr(storage, "user_for_token", lambda t: None)
    client = TestClient(app)
    files = {"file": ("t.csv", "date,description,amount\n")}
    h = {"Authorization": "Bearer guess"}
    assert [client.post("/analyze", files=files, headers=h).status_code for _ in range(3)] == [401, 401, 429]
    monkeypatch.setattr(api, "REQUESTS", RateLimiter(100, 60))
    assert client.post("/analyze", files=files, headers=h).status_code == 429  # failure limiter still tripped


def test_login_lockout_and_expiry(db):
    storage.register("alice", PW, db)
    for _ in range(storage.MAX_FAILS):
        with pytest.raises(storage.AuthError):
            storage.login("alice", "wrong-password!", path=db, now=1000)
    with pytest.raises(storage.LockedOut):  # even the right password is refused while locked
        storage.login("alice", PW, path=db, now=1001)
    assert storage.login("alice", PW, path=db, now=1000 + storage.BASE_LOCK + 1)  # lock expired
    with pytest.raises(storage.AuthError):  # success cleared the counter
        storage.login("alice", "wrong-password!", path=db, now=5000)
    with pytest.raises(storage.AuthError) as e:
        storage.login("alice", "wrong-password!", path=db, now=5001)
    assert not isinstance(e.value, storage.LockedOut)


def test_lockout_applies_to_unknown_users(db):
    for _ in range(storage.MAX_FAILS):
        with pytest.raises(storage.AuthError):
            storage.login("ghost", "whatever-pass", path=db, now=0)
    with pytest.raises(storage.LockedOut):
        storage.login("ghost", "whatever-pass", path=db, now=1)


def test_totp_rfc6238_vectors():
    secret = base64.b32encode(b"12345678901234567890").decode()
    for t, expected in [(59, "94287082"), (1111111109, "07081804"), (20000000000, "65353130")]:
        assert totp.code_at(secret, t, digits=8) == expected
    assert totp.verify(secret, totp.code_at(secret, 1000), 1000) is not None
    assert totp.verify(secret, totp.code_at(secret, 1000), 1000 + 300) is None  # expired
    assert totp.verify(secret, "abc123", 1000) is None


def test_mfa_flow(db):
    key = storage.register("alice", PW, db)
    secret = totp.generate_secret()
    t0 = 1_700_000_000
    with pytest.raises(storage.AuthError):
        storage.enable_mfa("alice", key, secret, "000000", db, now=t0)
    recovery = storage.enable_mfa("alice", key, secret, totp.code_at(secret, t0), db, now=t0)
    assert storage.mfa_enabled("alice", db) and len(recovery) == storage.RECOVERY_CODES

    with pytest.raises(storage.MFARequired):
        storage.login("alice", PW, path=db, now=t0)
    with pytest.raises(storage.AuthError):
        storage.login("alice", PW, "000000", path=db, now=t0 + 60)
    assert storage.login("alice", PW, totp.code_at(secret, t0 + 90), path=db, now=t0 + 90) == key
    with pytest.raises(storage.AuthError):  # replaying the same code is rejected
        storage.login("alice", PW, totp.code_at(secret, t0 + 90), path=db, now=t0 + 95)
    assert storage.login("alice", PW, recovery[0], path=db, now=t0 + 200) == key
    with pytest.raises(storage.AuthError):  # recovery codes are single-use
        storage.login("alice", PW, recovery[0], path=db, now=t0 + 300)
    raw = open(db, "rb").read()
    assert secret.encode() not in raw  # TOTP secret is encrypted at rest
    storage.disable_mfa("alice", db)
    assert storage.login("alice", PW, path=db, now=t0 + 400) == key


def test_mfa_not_probeable_without_password(db):
    key = storage.register("alice", PW, db)
    secret = totp.generate_secret()
    storage.enable_mfa("alice", key, secret, totp.code_at(secret, 1000), db, now=1000)
    with pytest.raises(storage.AuthError) as e:
        storage.login("alice", "wrong-password!", totp.code_at(secret, 2000), path=db, now=2000)
    assert not isinstance(e.value, storage.MFARequired)


def test_vault_roundtrip_and_server_storage(db):
    storage.register("alice", PW, db)
    blob = crypto.vault_seal("vault-pass-1", "date,description,amount\n2026-01-01,HULU,10")
    storage.save_vault("alice", blob, db)
    stored = storage.load_vault("alice", db)
    assert stored == blob and b"HULU" not in stored
    assert "HULU" in crypto.vault_open("vault-pass-1", stored)
    with pytest.raises(crypto.DecryptionError):
        crypto.vault_open("wrong-pass", stored)


def test_vault_browser_interop():
    # Produced by vault_component/vaultcrypto.js (WebCrypto) running in headless Edge.
    browser_blob = base64.b64decode(
        "U1YxolZpCVPvk2kFQtJ0ckFkeL3BrZh4yD6Qtz0vpum8euN0oBjlel1/3yfHp9OrtBK0vHRNtUxwfeVUoaY6MKo=")
    assert crypto.vault_open("js-pass-2", browser_blob) == "hello from browser"




# ---- v3 features ----
SAMPLE = lambda: (load_transactions("sample_data.csv"))


def test_cancellation_plan_and_affiliate():
    from plans import cancellation_plan
    df = SAMPLE()
    p = cancellation_plan(detect_subscriptions(df))
    assert not p.empty and (p["cancel_url"].str.startswith("http") | (p["cancel_url"] == "")).all()
    assert (p["est_affiliate_revenue"] >= 0).all()
    assert p["annual_saving"].sum() > 0


def test_price_history_and_alerts():
    from pricing import price_alerts, price_history
    df = SAMPLE()
    subs = detect_subscriptions(df)
    h = price_history(df, subs)
    assert len(h) >= 1 and (h["new_price"] > h["old_price"]).any()
    alerts = price_alerts(subs, df["date"].max())
    assert any("NETFLIX" in a.upper() for a in alerts)


def test_household_split_and_settlement():
    from household import settle, split_costs
    active = pd.DataFrame({"merchant": ["A", "B"], "annual_cost": [120.0, 240.0]})
    r = split_costs(active, {"A": ["ann", "bob"], "B": ["ann", "bob", "cy", "di"]}, {"A": "ann", "B": "bob"})
    assert r["share"]["ann"] == 10 and r["share"]["cy"] == 5
    assert round(sum(r["balance"].values()), 2) == 0
    owed = sum(a for _, _, a in r["settlements"])
    assert owed == pytest.approx(sum(b for b in r["balance"].values() if b > 0))
    assert settle({"x": 5, "y": -5}) == [("y", "x", 5.0)]


def test_saas_waste_analysis():
    from business import analyze_saas, load_saas
    df = load_saas("sample_saas.csv")
    r = analyze_saas(df, "2026-12-01")
    assert r["wasted_monthly"] > 0 and 0 < r["waste_pct"] < 100
    assert "Chat" in r["overlaps"] and "Adobe Creative Cloud" in r["low_utilization"]
    assert "Zoom" in set(r["renewing_soon"]["tool"])
    with pytest.raises(ValueError):
        load_saas(io.StringIO("tool,seats\nx,1"))


def test_ml_categorizer_generalises():
    from ml_categorizer import smart_categorize
    assert smart_categorize("NETFLIX") == "Streaming"  # rules win
    assert smart_categorize("SPOTFY PREMIUM") == "Streaming"  # typo the rules miss
    assert smart_categorize("PANERA BREAD") == "Dining"
    assert smart_categorize("QZXW VVKP") == "Uncategorized"


def test_renewal_email_builds():
    from alerts import build_email
    df = SAMPLE()
    subs = detect_subscriptions(df)
    msg = build_email(subs, df["date"].max(), "me@example.com", days=30)
    assert msg is not None and msg["To"] == "me@example.com" and "renewing" in msg["Subject"]
    assert build_email(subs.iloc[0:0], df["date"].max(), "me@example.com") is None


def test_plaid_sync_with_fake_http():
    from plaid_sync import PlaidClient, PlaidError
    calls = []

    def post(path, body):
        calls.append(path)
        if path == "/sandbox/public_token/create":
            return {"public_token": "pt"}
        if path == "/item/public_token/exchange":
            return {"access_token": "at"}
        return {"added": [{"date": "2026-01-02", "name": "NETFLIX", "merchant_name": "Netflix", "amount": 15.49},
                          {"date": "2026-01-03", "name": "PAYROLL", "amount": -2000},
                          {"date": "2026-01-04", "name": "PENDING", "amount": 5, "pending": True}],
                "next_cursor": "c", "has_more": False}
    cl = PlaidClient("id", "secret", post=post)
    df = cl.sync_transactions(cl.create_sandbox_token())
    assert list(df["description"]) == ["Netflix"] and df["amount"].iloc[0] == 15.49
    with pytest.raises(PlaidError):
        PlaidClient(client_id="", secret="")


def test_audit_log_has_no_secrets(db):
    storage.register("eve", "correct horse battery", path=db)
    for _ in range(5):
        with pytest.raises(storage.AuthError):
            storage.login("eve", "wrong password!!", path=db)
    events = [e["event"] for e in storage.audit_log("eve", path=db)]
    assert "register" in events and events.count("login_failed") == 4 and "account_locked" in events
    assert "correct horse" not in str(storage.audit_log(path=db))
    s = storage.admin_stats(path=db)
    assert s["users"] == 1 and s["locked_now"] == 1
    storage.delete_account("eve", path=db)
    assert storage.audit_log("eve", path=db) == []
