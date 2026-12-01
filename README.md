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
- **Encrypted multi-user accounts** (scrypt password hashing, AES-256-GCM at rest), **TOTP two-factor auth**, **login lockout & API rate limiting**, and a **browser-side encrypted vault** (WebCrypto)
- Token-authenticated REST API
- **Savings plan**: price-history tracking, price-hike alerts, cancellation links and cheaper-plan alternatives with an estimated affiliate-revenue model
- **Renewal email alerts** (`alerts.py`, SMTP, scheduled via GitHub Actions)
- **Household mode**: split subscriptions between members with minimal-transfer settlement
- **Business (SaaS) mode**: unused-seat waste, overlapping tools, renewal exposure for small companies
- **ML merchant categorizer** (TF-IDF char n-grams + logistic regression) that handles typos and unseen brands, with rules as the first pass
- **Plaid sandbox bank sync** (`plaid_sync.py`; needs free sandbox keys, tested offline with a fake HTTP layer)
- **Audit log + admin dashboard** (event names only, no secrets; set `SUBTRACK_ADMIN=<username>`)
- Dockerfile, GitHub Actions CI, 32 tests

## Deploy (free)
1. Go to https://share.streamlit.io, choose `CLiang46/subtrack`, main file `app.py`.
2. Optional secrets: `PLAID_CLIENT_ID`, `PLAID_SECRET`, `SUBTRACK_ADMIN`.
3. Note: Streamlit Cloud's disk is ephemeral, so accounts reset on redeploy; use a persistent volume (Docker) or a hosted DB for production.

## Run
**Full stack (React + FastAPI)**
```
pip install -r requirements.txt
alembic upgrade head                      # create the schema (dev also auto-creates it)
cd frontend && npm ci && npm run build    # or `npm run dev` for hot reload on :5173
cd .. && uvicorn server.main:app          # app + SPA on :8000, API docs at /docs
```
**Production-like (Postgres):** copy `.env.example` to `.env`, then `docker compose up --build`.

**Lightweight demo (Streamlit):** `streamlit run app.py`. **Tests:** `pytest` (backend), `cd frontend && npm test`.

## Architecture
```
React + TypeScript SPA (frontend/)  --JSON/HTTPS-->  FastAPI (server/)
   in-memory access token                routers  -> services -> repositories -> SQLAlchemy -> SQLite/Postgres
   httpOnly refresh cookie               Pydantic schemas, Alembic migrations, rate limits, audit log
                                         pure domain logic: analysis, categorizer, plans, pricing, household, business
```
- **Zero-knowledge data**: each user has a random data key wrapped by a scrypt key from their password. Transactions are AES-256-GCM encrypted rows; the server can't read them at rest.
- **Sessions**: short-lived JWT access token (carries the data key sealed under a server secret) plus rotating opaque refresh tokens with reuse detection that revokes the whole family. API keys (`sk_...`) also work as bearer tokens.
- **Layers**: `server/api` (HTTP only) -> `server/services` (business rules) -> `server/repositories` (queries) -> `server/db` (models/session). Legacy Streamlit demo uses `storage.py`; the browser-side vault lives only in the demo.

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
| Brute force | Login lockout after 5 failures (15 min, doubling per further failure, capped at 24 h), tracked even for unknown usernames; API limited to 30 req/min per IP plus a 5-bad-token/5-min block |
| 2FA (TOTP) | RFC 6238 authenticator codes (QR enrollment, replay-protected); secret encrypted with the user's key; 8 single-use hashed recovery codes; codes are only checked after the password is correct |
| Browser-side vault | WebCrypto AES-256-GCM + PBKDF2-SHA256 (210k iterations) in the browser; the server stores only ciphertext and never sees the passphrase. Format is cross-tested against Python and a real browser engine |
| Privacy | Guest mode stores nothing; one-click account deletion (right to erasure) |

**Limits (honest threat model):** the vault passphrase never reaches the server, but to *analyze* a vault the browser sends the decrypted CSV to the Streamlit server for the session, so the server briefly sees plaintext (full client-side analytics would need the analysis ported to the browser). Account-level data is encrypted at rest with a key derived from the password. Rate limiting is in-memory per process (use a shared store like Redis behind multiple workers). Transit security requires HTTPS (provided by Streamlit Cloud / a reverse proxy).

## Roadmap
Real bank sync in production (not just sandbox), SMS alerts, a fully client-side analytics engine, Redis-backed rate limiting, WebAuthn passkeys.
