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
- **Encrypted multi-user accounts** (scrypt password hashing, AES-256-GCM at rest) and token-authenticated API
- Dockerfile, GitHub Actions CI, 15 tests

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

## Security & privacy
| Concern | Approach |
|---|---|
| Passwords | scrypt (per-user random salt), constant-time comparison, min length 10; never stored in plaintext |
| Data at rest | AES-256-GCM per record; key derived from the password via scrypt with a *separate* salt, so the stored login hash can't decrypt data |
| Zero-knowledge | The encryption key exists only in the user's in-memory session - never written to disk; a forgotten password means unrecoverable data |
| Integrity | GCM auth tags + AAD binding each record to its user/row; tampering or wrong key raises `DecryptionError` |
| Dedupe | Keyed HMAC-SHA256 fingerprints, so duplicates are detected without storing plaintext |
| API auth | Bearer tokens, stored only as SHA-256 hashes; shown once; 5 MB upload cap |
| Privacy | Guest mode stores nothing; one-click account deletion (right to erasure) |

**Limits (honest threat model):** this is encryption at rest with a zero-knowledge key design, not browser-side end-to-end encryption - the Streamlit server briefly sees plaintext while analyzing. Transit security requires HTTPS (provided by Streamlit Cloud / a reverse proxy). Roadmap: client-side WebCrypto, MFA, rate limiting.

## Roadmap
Plaid bank sync, email/SMS renewal alerts, user accounts, ML-based merchant matching, cancellation-link directory.
