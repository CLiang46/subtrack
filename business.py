"""B2B mode: SaaS spend tracker for small companies (unused seats, overlaps, renewal exposure).

Input CSV columns: tool, vendor_category, seats, active_users, price_per_seat_month, renewal_date
"""
import pandas as pd

REQUIRED = {"tool", "vendor_category", "seats", "active_users", "price_per_seat_month", "renewal_date"}


def load_saas(source) -> pd.DataFrame:
    df = pd.read_csv(source)
    df.columns = [c.strip().lower() for c in df.columns]
    missing = REQUIRED - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {', '.join(sorted(missing))}")
    df["renewal_date"] = pd.to_datetime(df["renewal_date"])
    for c in ("seats", "active_users", "price_per_seat_month"):
        df[c] = pd.to_numeric(df[c])
    if (df["active_users"] > df["seats"]).any():
        raise ValueError("active_users cannot exceed seats")
    return df


def analyze_saas(df: pd.DataFrame, today, window_days: int = 60) -> dict:
    today = pd.Timestamp(today)
    d = df.copy()
    d["monthly_cost"] = d["seats"] * d["price_per_seat_month"]
    d["unused_seats"] = d["seats"] - d["active_users"]
    d["wasted_monthly"] = d["unused_seats"] * d["price_per_seat_month"]
    d["utilization"] = (d["active_users"] / d["seats"]).round(2)
    d["days_to_renewal"] = (d["renewal_date"] - today).dt.days
    overlap = (d.groupby("vendor_category")["tool"].apply(list)
               .loc[lambda s: s.map(len) > 1].to_dict())
    soon = d[(d["days_to_renewal"] >= 0) & (d["days_to_renewal"] <= window_days)]
    return {
        "table": d.sort_values("wasted_monthly", ascending=False).reset_index(drop=True),
        "total_monthly": round(d["monthly_cost"].sum(), 2),
        "wasted_monthly": round(d["wasted_monthly"].sum(), 2),
        "wasted_annual": round(d["wasted_monthly"].sum() * 12, 2),
        "waste_pct": round(d["wasted_monthly"].sum() / d["monthly_cost"].sum() * 100, 1) if len(d) else 0.0,
        "overlaps": overlap,
        "renewing_soon": soon[["tool", "renewal_date", "days_to_renewal", "monthly_cost"]].reset_index(drop=True),
        "low_utilization": d[d["utilization"] < 0.6]["tool"].tolist(),
    }
