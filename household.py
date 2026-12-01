"""Shared household mode: split subscriptions between members and compute who owes whom."""
import pandas as pd


def split_costs(active: pd.DataFrame, assignments: dict[str, list[str]], payer: dict[str, str]) -> dict:
    """assignments: merchant -> members sharing it (equal split). payer: merchant -> member who pays the bill.
    Returns per-member monthly share, amount paid, and net balance (positive = is owed money)."""
    members = {m for ms in assignments.values() for m in ms} | set(payer.values())
    share = dict.fromkeys(members, 0.0)
    paid = dict.fromkeys(members, 0.0)
    for _, s in active.iterrows():
        users = assignments.get(s["merchant"])
        if not users:
            continue
        monthly = s["annual_cost"] / 12
        for u in users:
            share[u] += monthly / len(users)
        if s["merchant"] in payer:
            paid[payer[s["merchant"]]] += monthly
    balance = {m: round(paid[m] - share[m], 2) for m in members}
    return {"share": {m: round(v, 2) for m, v in share.items()},
            "paid": {m: round(v, 2) for m, v in paid.items()},
            "balance": balance, "settlements": settle(balance)}


def settle(balance: dict[str, float]) -> list[tuple[str, str, float]]:
    """Greedy minimal-transfer settlement: list of (debtor, creditor, amount)."""
    debtors = sorted(((m, -b) for m, b in balance.items() if b < -0.005), key=lambda x: -x[1])
    creditors = sorted(((m, b) for m, b in balance.items() if b > 0.005), key=lambda x: -x[1])
    out, i, j = [], 0, 0
    debtors, creditors = [list(x) for x in debtors], [list(x) for x in creditors]
    while i < len(debtors) and j < len(creditors):
        amt = round(min(debtors[i][1], creditors[j][1]), 2)
        if amt > 0:
            out.append((debtors[i][0], creditors[j][0], amt))
        debtors[i][1] -= amt
        creditors[j][1] -= amt
        if debtors[i][1] < 0.005:
            i += 1
        if creditors[j][1] < 0.005:
            j += 1
    return out
