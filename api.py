"""REST API: POST a CSV, get subscriptions + insights as JSON.  Run: uvicorn api:app"""
import io

import pandas as pd
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile

import storage
from analysis import (detect_anomalies, detect_subscriptions, health_score, load_transactions,
                      savings_insights, upcoming_renewals)

app = FastAPI(title="SubTrack API", version="1.0")


def require_token(authorization: str = Header(default="")):
    """Bearer-token auth; tokens are compared via their SHA-256 hash."""
    token = authorization.removeprefix("Bearer ").strip()
    if not token or storage.user_for_token(token) is None:
        raise HTTPException(status_code=401, detail="Missing or invalid API token",
                            headers={"WWW-Authenticate": "Bearer"})


MAX_UPLOAD = 5 * 1024 * 1024


def _dates(frame, col):
    frame = frame.copy()
    frame[col] = pd.to_datetime(frame[col]).dt.strftime("%Y-%m-%d")
    return frame.to_dict("records")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/analyze", dependencies=[Depends(require_token)])
async def analyze(file: UploadFile = File(...)):
    raw = await file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="File too large (5 MB max)")
    try:
        df = load_transactions(io.BytesIO(raw))
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(e))
    today = df["date"].max()
    subs = detect_subscriptions(df)
    tips = savings_insights(subs, today)
    return {
        "as_of": today.strftime("%Y-%m-%d"),
        "health_score": health_score(df, subs, tips),
        "annual_recurring_cost": float(subs["annual_cost"].sum()),
        "potential_savings": round(sum(t["est_savings"] for t in tips), 2),
        "subscriptions": subs.assign(
            first_charge=subs["first_charge"].dt.strftime("%Y-%m-%d"),
            last_charge=subs["last_charge"].dt.strftime("%Y-%m-%d"),
            next_charge=subs["next_charge"].dt.strftime("%Y-%m-%d")).to_dict("records"),
        "insights": tips,
        "upcoming_renewals": _dates(upcoming_renewals(subs, today), "next_charge"),
        "anomalies": _dates(detect_anomalies(df, subs), "date"),
    }
