import base64
import io

import pandas as pd
import plotly.express as px
import segno
import streamlit as st
import streamlit.components.v1 as components

import storage
import totp
from analysis import (active_subscriptions, detect_anomalies, detect_subscriptions, forecast_spend,
                      health_score, load_transactions, monthly_spend, savings_insights,
                      simulate_cancellations, upcoming_renewals)

st.set_page_config(page_title="SubTrack", page_icon="💸", layout="wide")
st.title("💸 SubTrack")
st.caption("Find forgotten subscriptions, catch price hikes, forecast renewals, and see what you'd save.")

ss = st.session_state  # the encryption key lives only in this in-memory session, never on disk
vault_widget = components.declare_component("subtrack_vault", path="vault_component")


def mfa_panel():
    if storage.mfa_enabled(ss.user):
        st.write("✅ Two-factor authentication is on")
        if st.button("Turn off 2FA"):
            storage.disable_mfa(ss.user)
            st.rerun()
    elif "mfa_secret" not in ss:
        if st.button("Set up two-factor authentication"):
            ss.mfa_secret = totp.generate_secret()
            st.rerun()
    else:
        uri = totp.provisioning_uri(ss.mfa_secret, ss.user)
        png = io.BytesIO()
        segno.make(uri).save(png, kind="png", scale=5, border=2)
        st.image(png.getvalue(), caption="Scan with Google Authenticator, Authy, 1Password...")
        st.code(ss.mfa_secret, language=None)
        code = st.text_input("Enter the 6-digit code to confirm")
        if st.button("Enable 2FA"):
            try:
                ss.recovery_codes = storage.enable_mfa(ss.user, ss.key, ss.mfa_secret, code)
                del ss["mfa_secret"]
                st.rerun()
            except storage.AuthError as e:
                st.error(str(e))
    if "recovery_codes" in ss:
        st.warning("Save these one-time recovery codes now - they won't be shown again.")
        st.code("\n".join(ss.recovery_codes), language=None)
        if st.button("I've saved them"):
            del ss["recovery_codes"]
            st.rerun()


def auth_sidebar():
    st.header("Account")
    if "user" in ss:
        st.success(f"🔒 Signed in as {ss.user} (data encrypted at rest)")
        if st.button("Sign out"):
            ss.clear()
            st.rerun()
        with st.expander("Security & API"):
            mfa_panel()
            if st.button("Generate API token"):
                st.code(storage.issue_api_token(ss.user))
                st.caption("Shown once - only its hash is stored.")
            if st.checkbox("I understand this permanently deletes all my data") and st.button("Delete account"):
                storage.delete_account(ss.user)
                ss.clear()
                st.rerun()
        return
    mode = st.radio("Mode", ["Guest", "Sign in", "Register"], horizontal=True, label_visibility="collapsed")
    if mode == "Guest":
        st.caption("Guest data stays in this session and is never stored.")
        return
    u, p = st.text_input("Username"), st.text_input("Password", type="password")
    otp = st.text_input("Authentication or recovery code (if 2FA is on)") if mode == "Sign in" else None
    if st.button(mode):
        try:
            key = storage.login(u, p, otp) if mode == "Sign in" else storage.register(u, p)
            ss.user, ss.key = u.strip().lower(), key
            st.rerun()
        except storage.MFARequired as e:
            st.warning(str(e))
        except storage.AuthError as e:  # includes LockedOut
            st.error(str(e))
    if mode == "Register":
        st.caption("Your password derives your encryption key. We can't recover it - if you forget it, your data is unreadable.")


def vault_sidebar():
    """Browser-side encryption: the passphrase and key never reach the server."""
    with st.expander("🔐 Zero-knowledge vault"):
        st.caption("Encrypted in your browser with a passphrase the server never sees. "
                   "The server stores only ciphertext it cannot read.")
        sealed = storage.load_vault(ss.user)
        msg = vault_widget(sealed=base64.b64encode(sealed).decode() if sealed else None, key="vault", default=None)
        if msg and msg.get("ts") != ss.get("vault_ts"):
            ss.vault_ts = msg["ts"]
            if msg["action"] == "seal":
                storage.save_vault(ss.user, base64.b64decode(msg["blob"]))
                st.rerun()
            elif msg["action"] == "open":
                ss.vault_csv = msg["csv"]
        if "vault_csv" in ss:
            st.success("Vault unlocked - analyzing it below (kept in this session only).")


with st.sidebar:
    auth_sidebar()
    st.header("Data")
    up = st.file_uploader("Transactions CSV (date, description, amount[, category])", type="csv")
    signed_in = "user" in ss
    if signed_in:
        vault_sidebar()
    use_history = st.toggle("Include saved history", value=False, disabled=not signed_in)
    default_budget = storage.get_budget(ss.user, ss.key) if signed_in else 150.0
    budget = st.number_input("Monthly subscription budget ($)", 0.0, 5000.0, default_budget, 10.0)
    if signed_in and budget != default_budget:
        storage.set_budget(ss.user, ss.key, budget)

source = up if up is not None else io.StringIO(ss["vault_csv"]) if "vault_csv" in ss else "sample_data.csv"
try:
    df = load_transactions(source)
except Exception as e:
    st.error(f"Could not read file: {e}")
    st.stop()

if up is not None and signed_in and st.sidebar.button("Save to encrypted history"):
    st.sidebar.success(f"Saved {storage.save_transactions(ss.user, ss.key, df)} new transactions")
if use_history:
    hist = storage.load_history(ss.user, ss.key)
    if not hist.empty:
        df = pd.concat([hist, df]).drop_duplicates(["date", "description", "amount"]).sort_values("date")
if up is None and "vault_csv" not in ss:
    st.sidebar.info("Showing bundled sample data.")

today = df["date"].max()
subs = detect_subscriptions(df)
tips = savings_insights(subs, today)
active = active_subscriptions(subs, today)
monthly_cost = active["annual_cost"].sum() / 12
score = health_score(df, subs, tips)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Active subscriptions", len(active))
c2.metric("Monthly cost", f"${monthly_cost:,.0f}", f"{monthly_cost - budget:+,.0f} vs budget", delta_color="inverse")
c3.metric("Potential annual savings", f"${sum(t['est_savings'] for t in tips):,.0f}")
c4.metric("Subscription health", f"{score}/100")
if monthly_cost > budget:
    st.warning(f"Over budget by ${monthly_cost - budget:,.0f}/month.")

tab_over, tab_subs, tab_sim, tab_ren, tab_fc, tab_ins = st.tabs(
    ["Overview", "Subscriptions", "What-if simulator", "Renewals", "Forecast", "Insights & anomalies"])

with tab_over:
    a, b = st.columns(2)
    a.plotly_chart(px.bar(monthly_spend(df), x="month", y="amount", color="category",
                          title="Monthly spend by category"), width="stretch")
    if not active.empty:
        b.plotly_chart(px.pie(active, names="category", values="annual_cost", hole=0.5,
                              title="Recurring cost by category"), width="stretch")

with tab_subs:
    show = subs.assign(status=["Active" if m in set(active["merchant"]) else "Inactive" for m in subs["merchant"]])
    st.dataframe(show, width="stretch", hide_index=True)
    st.download_button("Download CSV", show.to_csv(index=False), "subscriptions.csv")

with tab_sim:
    st.write("Pick subscriptions to cancel and see the impact.")
    pick = st.multiselect("Cancel", list(active["merchant"]))
    r = simulate_cancellations(subs, pick)
    x, y, z = st.columns(3)
    x.metric("Per month", f"${r['monthly']:,.2f}")
    y.metric("Per year", f"${r['annual']:,.2f}")
    z.metric("Over 5 years", f"${r['five_year']:,.2f}")

with tab_ren:
    days = st.slider("Look ahead (days)", 7, 90, 30)
    ren = upcoming_renewals(subs, today, days)
    st.dataframe(ren, width="stretch", hide_index=True)
    st.metric(f"Due in next {days} days", f"${ren['amount'].sum():,.2f}")

with tab_fc:
    fc = forecast_spend(subs, today)
    if fc.empty:
        st.info("No active subscriptions to forecast.")
    else:
        st.plotly_chart(px.bar(fc, x="month", y="amount", color="merchant",
                               title="Projected recurring spend, next 12 months"), width="stretch")

with tab_ins:
    st.subheader("Savings opportunities")
    st.dataframe(pd.DataFrame(tips), width="stretch", hide_index=True) if tips else st.success("None found")
    st.subheader("Unusual one-off charges")
    an = detect_anomalies(df, subs)
    st.dataframe(an, width="stretch", hide_index=True) if len(an) else st.caption("No anomalies.")
