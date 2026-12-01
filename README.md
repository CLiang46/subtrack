# SubTrack

Upload card/bank transactions; SubTrack finds recurring subscriptions, catches price hikes, forecasts renewals, and quantifies savings.

![CI](https://github.com/CLiang46/subtrack/actions/workflows/ci.yml/badge.svg)

## Features
- **Merchant normalization + auto-categorization** (`NETFLIX.COM 8004 CA` -> `NETFLIX`, Streaming)
- **Subscription detection** - weekly/monthly/yearly cadence with stable-amount check
- **Price-hike detection** - flags when a recurring charge steps up
- **Renewal calendar & 12-month forecast** of recurring spend
- **What-if simulator** - cancel services, see monthly / annual / 5-year impact
- **Savings engine** - annual-plan switches, overlapping services, price hikes, possibly-cancelled charges
- **Anomaly detection** - unusual one-off charges (robust MAD z-score per category)
- **Subscription health score** (0-100) and monthly budget alerts
- **SQLite history** with de-duplicated imports
- **REST API** (FastAPI) - `POST /analyze` with a CSV, JSON out
- Dockerfile, GitHub Actions CI, 11 tests

## Run
```
pip install -r requirements.txt
python make_sample.py
streamlit run app.py          # dashboard
uvicorn api:app               # API docs at /docs
pytest
docker build -t subtrack . && docker run -p 8501:8501 subtrack
```

## Architecture
`categorizer.py` (cleaning) -> `analysis.py` (pure, tested analytics) -> `app.py` (Streamlit UI) / `api.py` (FastAPI); `storage.py` persists to SQLite.

## Business case
Consumers lose hundreds per year to forgotten and creeping subscriptions. Revenue paths: freemium with bank sync (Plaid) as the paid tier, affiliate commissions on cheaper-plan switches, and a B2B SaaS-spend version for small businesses. The API enables embedding in fintech apps.

## Roadmap
Plaid bank sync, email/SMS renewal alerts, user accounts, ML-based merchant matching, cancellation-link directory.
