"""Generate sample_data.csv: messy merchant names, a price hike, a cancelled sub, one-off noise."""
import random

import pandas as pd

random.seed(1)
rows = []
months = pd.date_range("2026-01-05", periods=11, freq="MS")
subs = [("NETFLIX.COM 8004", 15.49), ("SPOTIFY USA", 11.99), ("DISNEY PLUS", 13.99),
        ("PLANET FITNESS #4471", 39.00), ("APPLE.COM/BILL ICLOUD", 2.99), ("ADOBE CC", 54.99),
        ("OPENAI CHATGPT", 20.00)]
for name, amt in subs:
    for i, d in enumerate(months):
        if name == "DISNEY PLUS" and i > 6:
            continue  # cancelled
        price = amt + (3.00 if name == "NETFLIX.COM 8004" and i >= 9 else 0)  # Netflix hike
        rows.append((d + pd.Timedelta(days=random.randint(0, 2)), name, price, "Uncategorized"))
rows.append(("2026-03-15", "AMAZON PRIME", 139.00, "Streaming"))
for _ in range(160):
    d = pd.Timestamp("2026-01-01") + pd.Timedelta(days=random.randint(0, 330))
    n, lo, hi = random.choice([("WHOLE FOODS", 20, 90), ("UBER", 8, 40), ("CHIPOTLE", 9, 18), ("SHELL", 25, 60)])
    rows.append((d, f"{n} {random.randint(100, 999)}", round(random.uniform(lo, hi), 2), "Uncategorized"))
rows.append(("2026-08-20", "WHOLE FOODS 555", 480.00, "Uncategorized"))  # anomaly
pd.DataFrame(rows, columns=["date", "description", "amount", "category"]).to_csv("sample_data.csv", index=False)
