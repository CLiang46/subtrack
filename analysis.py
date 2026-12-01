"""Core analytics: load, normalize, detect subscriptions, price hikes,
renewals, forecast, anomalies, savings insights, and a health score."""
import pandas as pd

from categorizer import categorize, normalize_merchant

REQUIRED = ["date", "description", "amount"]
PERIODS = {"weekly": (6, 8, 52, 7), "monthly": (27, 34, 12, 30), "yearly": (350, 380, 1, 365)}


def load_transactions(source) -> pd.DataFrame:
    df = pd.read_csv(source)
    df.columns = [c.strip().lower() for c in df.columns]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"CSV missing columns: {missing}")
    df["date"] = pd.to_datetime(df["date"], format="mixed").dt.normalize()
    df["amount"] = pd.to_numeric(df["amount"]).abs()
    df["description"] = df["description"].astype(str).map(normalize_merchant)
    if "category" not in df.columns:
        df["category"] = "Uncategorized"
    df["category"] = [
        c if c != "Uncategorized" else categorize(d) for d, c in zip(df["description"], df["category"])
    ]
    return df.sort_values("date").reset_index(drop=True)


def detect_subscriptions(df: pd.DataFrame, min_occurrences: int = 3, tolerance: float = 0.10) -> pd.DataFrame:
    """Merchant is a subscription if it repeats at a regular interval with a stable amount.
    A trailing price change (latest charge higher) is allowed and reported as a price hike."""
    rows = []
    for name, g in df.groupby("description"):
        if len(g) < min_occurrences:
            continue
        median_gap = g["date"].diff().dt.days.dropna().median()
        period = next((p for p, (lo, hi, *_) in PERIODS.items() if lo <= median_gap <= hi), None)
        if period is None:
            continue
        _, _, per_year, step = PERIODS[period]
        amounts = g["amount"].tolist()
        latest = amounts[-1]
        # split at the last price change: before = old price, after = current price
        cut = next((i for i in range(len(amounts) - 1, -1, -1)
                    if abs(amounts[i] - latest) / latest > tolerance), None)
        old, new = (amounts[:cut + 1], amounts[cut + 1:]) if cut is not None else ([], amounts)
        base = pd.Series(old).median() if old else None
        hike = base is not None and latest > base * (1 + tolerance) and len(old) >= 2
        segments = [old, new] if hike else [amounts]
        if any(len(sg) and (pd.Series(sg).sub(pd.Series(sg).median()).abs() / pd.Series(sg).median()).max() > tolerance
               for sg in segments):
            continue
        last = g["date"].max()
        rows.append({
            "merchant": name,
            "category": g["category"].iloc[-1],
            "period": period,
            "amount": round(latest, 2),
            "annual_cost": round(latest * per_year, 2),
            "first_charge": g["date"].min(),
            "last_charge": last,
            "next_charge": last + pd.Timedelta(days=step),
            "charges": len(g),
            "price_hike_pct": round((latest / base - 1) * 100, 1) if hike else 0.0,
            "lifetime_spend": round(g["amount"].sum(), 2),
        })
    cols = ["merchant", "category", "period", "amount", "annual_cost", "first_charge",
            "last_charge", "next_charge", "charges", "price_hike_pct", "lifetime_spend"]
    out = pd.DataFrame(rows, columns=cols)
    return out.sort_values("annual_cost", ascending=False).reset_index(drop=True)


def active_subscriptions(subs: pd.DataFrame, today) -> pd.DataFrame:
    """Subscriptions whose last charge is within 1.6x their billing interval."""
    today = pd.Timestamp(today)
    if subs.empty:
        return subs
    steps = subs["period"].map(lambda p: PERIODS[p][3])
    return subs[(today - subs["last_charge"]).dt.days <= steps * 1.6]


def _roll_forward(today):
    def f(r):
        step = PERIODS[r["period"]][3]
        n = r["next_charge"]
        while n < today:
            n += pd.Timedelta(days=step)
        return n
    return f


def upcoming_renewals(subs: pd.DataFrame, today, days: int = 30) -> pd.DataFrame:
    today = pd.Timestamp(today)
    cols = ["merchant", "amount", "next_charge", "days_until"]
    act = active_subscriptions(subs, today).copy()
    if act.empty:
        return pd.DataFrame(columns=cols)
    act["next_charge"] = act.apply(_roll_forward(today), axis=1)
    act["days_until"] = (act["next_charge"] - today).dt.days
    return act[act["days_until"] <= days].sort_values("days_until")[cols].reset_index(drop=True)


def forecast_spend(subs: pd.DataFrame, today, months: int = 12) -> pd.DataFrame:
    """Projected recurring spend per month from active subscriptions."""
    today = pd.Timestamp(today)
    rows = []
    end = today + pd.DateOffset(months=months)
    for _, r in active_subscriptions(subs, today).iterrows():
        step = PERIODS[r["period"]][3]
        d = _roll_forward(today)(r)
        while d <= end:
            rows.append({"month": d.to_period("M").strftime("%Y-%m"), "merchant": r["merchant"], "amount": r["amount"]})
            d += pd.Timedelta(days=step)
    return pd.DataFrame(rows, columns=["month", "merchant", "amount"])


def detect_anomalies(df: pd.DataFrame, subs: pd.DataFrame, z: float = 3.5) -> pd.DataFrame:
    """One-off charges unusually large for their category (robust modified z-score)."""
    d = df[~df["description"].isin(subs["merchant"])]
    cols = ["date", "description", "category", "amount", "score"]
    out = []
    for _, g in d.groupby("category"):
        if len(g) < 8:
            continue
        med = g["amount"].median()
        mad = (g["amount"] - med).abs().median() or 1e-9
        g = g.assign(score=(0.6745 * (g["amount"] - med) / mad).round(1))
        out.append(g[g["score"] > z])
    if not out:
        return pd.DataFrame(columns=cols)
    return pd.concat(out)[cols].sort_values("score", ascending=False).reset_index(drop=True)


def savings_insights(subs: pd.DataFrame, today=None) -> list[dict]:
    today = pd.Timestamp(today or pd.Timestamp.today())
    tips = []
    act = active_subscriptions(subs, today)
    for _, s in act.iterrows():
        if s["period"] == "monthly" and s["annual_cost"] >= 60:
            tips.append({"merchant": s["merchant"], "type": "Annual plan",
                         "tip": "Switch to an annual plan (often ~15% cheaper).",
                         "est_savings": round(s["annual_cost"] * 0.15, 2)})
        if s["price_hike_pct"] > 0:
            tips.append({"merchant": s["merchant"], "type": "Price hike",
                         "tip": f"Price rose {s['price_hike_pct']}% - renegotiate or look for alternatives.",
                         "est_savings": round(s["annual_cost"] * s["price_hike_pct"] / (100 + s["price_hike_pct"]), 2)})
    for cat, g in act.groupby("category"):
        if len(g) >= 2 and cat in ("Streaming", "Health"):
            tips.append({"merchant": ", ".join(g["merchant"]), "type": "Overlap",
                         "tip": f"{len(g)} overlapping '{cat}' services - keep the one you use most.",
                         "est_savings": round(float(g["annual_cost"].sum() - g["annual_cost"].max()), 2)})
    for _, s in subs.drop(act.index).iterrows():
        tips.append({"merchant": s["merchant"], "type": "Possibly cancelled",
                     "tip": f"No charge since {s['last_charge']:%b %d} - confirm it was cancelled.",
                     "est_savings": 0.0})
    return sorted(tips, key=lambda t: -t["est_savings"])


def monthly_spend(df: pd.DataFrame) -> pd.DataFrame:
    m = df.groupby([df["date"].dt.to_period("M").astype(str), "category"])["amount"].sum()
    return m.reset_index().rename(columns={"date": "month"})


def health_score(df: pd.DataFrame, subs: pd.DataFrame, tips: list[dict]) -> int:
    """0-100: penalizes recurring share of spend, avoidable savings, and price hikes."""
    months = max(df["date"].dt.to_period("M").nunique(), 1)
    total = df["amount"].sum() / months * 12
    recurring = subs["annual_cost"].sum()
    share = recurring / total if total else 0
    avoidable = sum(t["est_savings"] for t in tips) / max(recurring, 1)
    score = 100 - 120 * share - 40 * min(avoidable, 1) - 5 * int((subs["price_hike_pct"] > 0).sum())
    return int(max(0, min(100, round(score))))


def simulate_cancellations(subs: pd.DataFrame, cancelled: list[str]) -> dict:
    annual = round(float(subs[subs["merchant"].isin(cancelled)]["annual_cost"].sum()), 2)
    return {"monthly": round(annual / 12, 2), "annual": annual, "five_year": round(annual * 5, 2)}
