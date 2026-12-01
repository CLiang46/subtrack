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


def test_storage_dedupes(tmp_path):
    db = str(tmp_path / "t.db")
    df = load_transactions(csv(monthly("hulu", 10, 3)))
    assert storage.save_transactions(df, db) == 3
    assert storage.save_transactions(df, db) == 0
    storage.set_budget(99, db)
    assert storage.get_budget(db) == 99 and len(storage.load_history(db)) == 3


def test_api():
    client = TestClient(app)
    r = client.post("/analyze", files={"file": ("t.csv", "\n".join(["date,description,amount"] + monthly("hulu", 10, 5)))})
    body = r.json()
    assert r.status_code == 200 and body["subscriptions"][0]["merchant"] == "HULU"
    assert client.post("/analyze", files={"file": ("t.csv", "a,b\n1,2")}).status_code == 422
