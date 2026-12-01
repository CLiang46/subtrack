"""Price-history tracking and price-hike alerts."""
import pandas as pd


def price_history(df: pd.DataFrame, subs: pd.DataFrame) -> pd.DataFrame:
    """One row per price change of each detected subscription: merchant, date, old, new, change_pct."""
    cols = ["merchant", "date", "old_price", "new_price", "change_pct"]
    rows = []
    for merchant in subs["merchant"]:
        g = df[df["description"] == merchant].sort_values("date")
        prev = None
        for d, a in zip(g["date"], g["amount"]):
            if prev is not None and abs(a - prev) / prev > 0.02:
                rows.append({"merchant": merchant, "date": d, "old_price": round(prev, 2),
                             "new_price": round(a, 2), "change_pct": round((a / prev - 1) * 100, 1)})
            prev = a
    return pd.DataFrame(rows, columns=cols)


def price_alerts(subs: pd.DataFrame, today) -> list[str]:
    """Human-readable alerts for subscriptions that raised their price, with the yearly impact."""
    out = []
    for _, s in subs[subs["price_hike_pct"] > 0].iterrows():
        old = s["amount"] / (1 + s["price_hike_pct"] / 100)
        extra = (s["amount"] - old) * s["annual_cost"] / s["amount"]
        out.append(f"{s['merchant']} raised its price {s['price_hike_pct']:.1f}% "
                   f"(${old:.2f} -> ${s['amount']:.2f}); that costs you ${extra:,.2f} more per year.")
    return out
