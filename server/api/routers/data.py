from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from analysis import active_subscriptions, detect_subscriptions
from business import analyze_saas, load_saas
from household import split_costs
from server.api.deps import Principal, admin_only, current
from server.config import Settings, get_settings
from server.db.session import get_db
from server.repositories.repos import AuditRepo, TransactionRepo, UserRepo
from server.schemas.models import BudgetIn, HouseholdIn, SimulateIn
from server.services.data import DataService
from server.services.reports import build_report, simulate

ROOT = Path(__file__).resolve().parents[3]
router = APIRouter(tags=["data"])


def jsonable(o):
    if isinstance(o, pd.DataFrame):
        o = o.copy()
        for c in o.columns:
            if pd.api.types.is_datetime64_any_dtype(o[c]):
                o[c] = o[c].dt.strftime("%Y-%m-%d")
        return o.astype(object).where(o.notna(), None).to_dict("records")
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    if isinstance(o, pd.Timestamp):
        return o.strftime("%Y-%m-%d")
    if hasattr(o, "item"):
        return o.item()
    return o


async def read_upload(file: UploadFile, s: Settings) -> bytes:
    raw = await file.read(s.max_upload_bytes + 1)
    if len(raw) > s.max_upload_bytes:
        raise HTTPException(413, "File too large")
    return raw


@router.post("/transactions/import")
async def import_csv(file: UploadFile = File(...), p: Principal = Depends(current), db: Session = Depends(get_db),
                     s: Settings = Depends(get_settings)):
    svc = DataService(db)
    result = svc.import_df(p.user, p.dek, svc.parse_csv(await read_upload(file, s)))
    AuditRepo(db).log("import", p.user.id, p.user.username)
    return result


@router.delete("/transactions", status_code=204)
def delete_transactions(p: Principal = Depends(current), db: Session = Depends(get_db)):
    TransactionRepo(db).delete_all(p.user.id)
    AuditRepo(db).log("delete_data", p.user.id, p.user.username)


@router.get("/budget")
def get_budget(p: Principal = Depends(current), db: Session = Depends(get_db)):
    return {"budget": DataService(db).get_budget(p.user, p.dek)}


@router.put("/budget")
def put_budget(body: BudgetIn, p: Principal = Depends(current), db: Session = Depends(get_db)):
    DataService(db).set_budget(p.user, p.dek, body.budget)
    return {"budget": body.budget}


@router.get("/analytics/report")
def report(days: int = 30, p: Principal = Depends(current), db: Session = Depends(get_db)):
    svc = DataService(db)
    return jsonable(build_report(svc.load_df(p.user, p.dek), svc.get_budget(p.user, p.dek), min(max(days, 1), 365)))


@router.post("/analytics/simulate")
def simulate_route(body: SimulateIn, p: Principal = Depends(current), db: Session = Depends(get_db)):
    return jsonable(simulate(DataService(db).load_df(p.user, p.dek), body.cancel))


@router.get("/demo/report")
def demo_report(days: int = 30):
    df = DataService.parse_csv((ROOT / "sample_data.csv").read_bytes())
    return jsonable(build_report(df, 150.0, min(max(days, 1), 365)))


@router.post("/household/split")
def household(body: HouseholdIn, p: Principal = Depends(current), db: Session = Depends(get_db)):
    df = DataService(db).load_df(p.user, p.dek)
    if df.empty:
        raise HTTPException(400, "No data")
    active = active_subscriptions(detect_subscriptions(df), df["date"].max())
    return jsonable(split_costs(active, body.assignments, body.payers))


@router.post("/business/analyze")
async def business(file: UploadFile | None = File(default=None), p: Principal = Depends(current),
                   s: Settings = Depends(get_settings)):
    import io
    try:
        src = io.BytesIO(await read_upload(file, s)) if file else ROOT / "sample_saas.csv"
        df = load_saas(src)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return jsonable(analyze_saas(df, pd.Timestamp.today().normalize()))


@router.get("/admin/stats")
def admin_stats(p: Principal = Depends(admin_only), db: Session = Depends(get_db)):
    return {"users": UserRepo(db).counts(), "events": AuditRepo(db).counts()}


@router.get("/admin/audit")
def admin_audit(limit: int = 100, p: Principal = Depends(admin_only), db: Session = Depends(get_db)):
    return [{"id": e.id, "event": e.event, "username": e.username, "ip": e.ip,
             "at": e.created_at.isoformat() if getattr(e, "created_at", None) else None}
            for e in AuditRepo(db).recent(min(limit, 500))]


@router.get("/health")
def health():
    return {"status": "ok"}
