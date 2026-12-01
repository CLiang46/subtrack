import pandas as pd
import plotly.express as px
import streamlit as st

import storage
from analysis import (active_subscriptions, detect_anomalies, detect_subscriptions, forecast_spend,
                      health_score, load_transactions, monthly_spend, savings_insights,
                      simulate_cancellations, upcoming_renewals)

st.set_page_config(page_title="SubTrack", page_icon="💸", layout="wide")
st.title("💸 SubTrack")
st.caption("Find forgotten subscriptions, catch price hikes, forecast renewals, and see what you'd save.")

with st.sidebar:
    st.header("Data")
    up = st.file_uploader("Transactions CSV (date, description, amount[, category])", type="csv")
    use_history = st.toggle("Include saved history", value=False)
    budget = st.number_input("Monthly subscription budget ($)", 0.0, 5000.0, storage.get_budget(), 10.0)
    storage.set_budget(budget)

try:
    df = load_transactions(up if up is not None else "sample_data.csv")
except Exception as e:
    st.error(f"Could not read file: {e}")
    st.stop()

if up is not None and st.sidebar.button("Save to history"):
    st.sidebar.success(f"Saved {storage.save_transactions(df)} new transactions")
if use_history:
    hist = storage.load_history()
    if not hist.empty:
        df = pd.concat([hist, df]).drop_duplicates(["date", "description", "amount"]).sort_values("date")
if up is None:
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
