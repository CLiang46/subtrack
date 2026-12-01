"""Cancellation assistant: where to cancel, cheaper alternatives, and affiliate revenue estimates."""
import pandas as pd

# keyword -> (cancel_url, how, [(alternative, monthly_price, note)])
DIRECTORY = {
    "NETFLIX": ("https://www.netflix.com/cancelplan", "Account > Membership > Cancel",
                [("Netflix Standard with ads", 7.99, "Same catalog, ads included")]),
    "SPOTIFY": ("https://www.spotify.com/account/subscription/", "Account > Your plan > Cancel",
                [("Spotify Duo / Family", 6.0, "Per-person cost when shared")]),
    "DISNEY": ("https://www.disneyplus.com/account", "Account > Subscription > Cancel",
               [("Disney+ with ads", 7.99, "Cheaper tier")]),
    "HULU": ("https://secure.hulu.com/account", "Account > Cancel", [("Hulu with ads", 7.99, "Cheaper tier")]),
    "YOUTUBE": ("https://www.youtube.com/paid_memberships", "Paid memberships > Deactivate",
                [("YouTube Premium Family", 5.0, "Per-person cost when shared")]),
    "ADOBE": ("https://account.adobe.com/plans", "Plans > Manage > Cancel (watch the early-termination fee)",
              [("Affinity / Canva", 12.99, "One-off or cheaper alternatives")]),
    "DROPBOX": ("https://www.dropbox.com/account/plan", "Plan > Cancel", [("Google One 100GB", 1.99, "Cheaper storage")]),
    "ICLOUD": ("https://support.apple.com/billing", "Settings > Apple ID > Subscriptions", []),
    "GITHUB": ("https://github.com/settings/billing", "Settings > Billing and plans", []),
    "OPENAI": ("https://chat.openai.com/#settings", "Settings > Manage subscription", []),
    "PELOTON": ("https://www.onepeloton.com/preferences/subscriptions", "Preferences > Subscriptions > Cancel",
                [("Peloton App One", 12.99, "App-only tier")]),
    "PLANET": ("https://www.planetfitness.com", "Visit your home gym or mail a cancellation letter", []),
    "GYM": ("", "Check the contract: many gyms require in-person or certified-mail cancellation", []),
    "HEADSPACE": ("https://www.headspace.com/settings", "Settings > Subscription > Cancel", []),
}

AFFILIATE_RATE = 0.20  # assumed commission on the first year of a switched plan (illustrative)


def _lookup(merchant: str):
    m = merchant.upper()
    for key, val in DIRECTORY.items():
        if key in m:
            return val
    return None


def cancellation_plan(subs: pd.DataFrame) -> pd.DataFrame:
    cols = ["merchant", "cancel_url", "how", "alternative", "alt_monthly", "monthly_saving",
            "annual_saving", "est_affiliate_revenue"]
    rows = []
    for _, s in subs.iterrows():
        hit = _lookup(s["merchant"])
        if hit is None:
            continue
        url, how, alts = hit
        monthly = s["annual_cost"] / 12
        best = min(alts, key=lambda a: a[1]) if alts else None
        saving = max(monthly - best[1], 0) if best else 0.0
        rows.append({
            "merchant": s["merchant"], "cancel_url": url, "how": how,
            "alternative": best[0] if best and saving > 0 else "",
            "alt_monthly": best[1] if best and saving > 0 else None,
            "monthly_saving": round(saving, 2), "annual_saving": round(saving * 12, 2),
            "est_affiliate_revenue": round(saving * 12 * AFFILIATE_RATE, 2),
        })
    return pd.DataFrame(rows, columns=cols)
