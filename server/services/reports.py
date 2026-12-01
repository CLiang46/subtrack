"""Pure analytics orchestration: DataFrame in, JSON-ready report out (no database or HTTP here)."""
import pandas as pd

from analysis import (active_subscriptions, detect_anomalies, detect_subscriptions, forecast_spend,
                      health_score, monthly_spend, savings_insights, simulate_cancellations, upcoming_renewals)
from plans import cancellation_plan
from pricing import price_alerts, price_history


def _records(df: pd.DataFrame) -> list[dict]:
    out = df.copy()
    for c in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[c]):
            out[c] = out[c].dt.strftime("%Y-%m-%d")
    return out.astype(object).where(out.notna(), None).to_dict("records")


def build_report(df: pd.DataFrame, budget: float, days: int = 30) -> dict:
    if df.empty:
        return {"empty": True}
    today = df["date"].max()
    subs = detect_subscriptions(df)
    tips = savings_insights(subs, today)
    active = active_subscriptions(subs, today)
    active_names = set(active["merchant"])
    monthly = float(active["annual_cost"].sum() / 12) if len(active) else 0.0
    ren = upcoming_renewals(subs, today, days)
    return {
        "empty": False,
        "as_of": today.strftime("%Y-%m-%d"),
        "kpis": {"active": int(len(active)), "monthly_cost": round(monthly, 2), "budget": budget,
                 "over_budget": round(max(monthly - budget, 0), 2),
                 "potential_savings": round(sum(t["est_savings"] for t in tips), 2),
                 "health": health_score(df, subs, tips), "transactions": int(len(df))},
        "subscriptions": _records(subs.assign(active=subs["merchant"].isin(active_names))),
        "monthly_spend": _records(monthly_spend(df)),
        "renewals": _records(ren),
        "forecast": _records(forecast_spend(subs, today)),
        "insights": tips,
        "anomalies": _records(detect_anomalies(df, subs)),
        "price_history": _records(price_history(df, subs)),
        "price_alerts": price_alerts(subs, today),
        "savings_plan": _records(cancellation_plan(active)),
    }


def simulate(df: pd.DataFrame, cancel: list[str]) -> dict:
    if df.empty:
        return {"monthly": 0.0, "annual": 0.0, "five_year": 0.0}
    return simulate_cancellations(detect_subscriptions(df), cancel)
