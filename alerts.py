"""Renewal email alerts. Run on a schedule (cron / GitHub Actions):

    python alerts.py --csv sample_data.csv --to you@example.com --days 7          # dry run: prints email
    SMTP_HOST=... SMTP_USER=... SMTP_PASS=... python alerts.py ... --send
"""
import argparse
import os
import smtplib
from email.message import EmailMessage

import pandas as pd

from analysis import detect_subscriptions, load_transactions, upcoming_renewals
from pricing import price_alerts


def build_email(subs: pd.DataFrame, today, to: str, days: int = 7, sender: str = "alerts@subtrack.local"):
    ren = upcoming_renewals(subs, today, days)
    hikes = price_alerts(subs, today)
    if ren.empty and not hikes:
        return None
    lines = [f"Hi! Here is your SubTrack summary for the next {days} days.", ""]
    if not ren.empty:
        lines.append("Upcoming charges:")
        lines += [f"  - {r.merchant}: ${r.amount:.2f} on {r.next_charge:%b %d} (in {r.days_until} days)"
                  for r in ren.itertuples()]
        lines += [f"  Total: ${ren['amount'].sum():.2f}", ""]
    if hikes:
        lines += ["Price increases:"] + [f"  - {h}" for h in hikes] + [""]
    lines.append("Cancel anything you no longer use before it renews.")
    msg = EmailMessage()
    msg["Subject"] = f"SubTrack: ${ren['amount'].sum():.2f} renewing in the next {days} days"
    msg["From"], msg["To"] = sender, to
    msg.set_content("\n".join(lines))
    return msg


def send(msg: EmailMessage, host: str, port: int, user: str, password: str):
    with smtplib.SMTP(host, port) as s:
        s.starttls()
        s.login(user, password)
        s.send_message(msg)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--csv", required=True)
    p.add_argument("--to", required=True)
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--send", action="store_true", help="actually send via SMTP_* env vars")
    a = p.parse_args()
    df = load_transactions(a.csv)
    today = df["date"].max() if not a.send else pd.Timestamp.today().normalize()
    msg = build_email(detect_subscriptions(df), today, a.to, a.days, os.getenv("SMTP_FROM", "alerts@subtrack.local"))
    if msg is None:
        print("Nothing to report.")
    elif a.send:
        send(msg, os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), os.environ["SMTP_USER"],
             os.environ["SMTP_PASS"])
        print("Sent.")
    else:
        print(msg)


if __name__ == "__main__":
    main()
