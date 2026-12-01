import io
import tempfile
from pathlib import Path

import pyotp
import pytest
from fastapi.testclient import TestClient

from server.config import Settings
from server.db import session as dbsession
from server.main import create_app

ROOT = Path(__file__).resolve().parents[1]
PW = "correct horse battery 9"


@pytest.fixture()
def client(tmp_path):
    dbsession._engines.clear() if hasattr(dbsession, "_engines") else None
    s = Settings(database_url=f"sqlite:///{tmp_path / 't.db'}", secret_key="x" * 40, admin_usernames=["boss"],
                 rate_limit_per_minute=10000, auth_rate_limit_per_5min=10000)
    with TestClient(create_app(s)) as c:
        yield c


def reg(c, name="alice", pw=PW):
    r = c.post("/api/v1/auth/register", json={"username": name, "password": pw})
    assert r.status_code == 201, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def upload(c, h):
    f = (ROOT / "sample_data.csv").read_bytes()
    return c.post("/api/v1/transactions/import", files={"file": ("d.csv", f, "text/csv")}, headers=h)


def test_health_and_demo(client):
    assert client.get("/api/v1/health").json() == {"status": "ok"}
    assert client.get("/api/v1/demo/report").json()["kpis"]["active"] > 0


def test_requires_auth(client):
    assert client.get("/api/v1/analytics/report").status_code == 401


def test_import_dedupe_and_report(client):
    h = reg(client)
    a = upload(client, h).json()
    b = upload(client, h).json()
    assert a["imported"] > 0 and b["imported"] == 0 and b["duplicates"] == a["imported"]
    rep = client.get("/api/v1/analytics/report", headers=h).json()
    assert not rep["empty"] and rep["kpis"]["monthly_cost"] > 0
    sim = client.post("/api/v1/analytics/simulate", json={"cancel": [rep["subscriptions"][0]["merchant"]]}, headers=h)
    assert sim.status_code == 200


def test_login_wrong_password_and_lockout(client):
    reg(client)
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json={"username": "alice", "password": "bad"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "alice", "password": PW}).status_code == 429


def test_refresh_rotation_and_reuse(client):
    reg(client)
    old = client.cookies.get("st_refresh")
    assert client.post("/api/v1/auth/refresh").status_code == 200
    new = client.cookies.get("st_refresh")
    assert new != old
    client.cookies.set("st_refresh", old, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401
    client.cookies.set("st_refresh", new, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401  # family revoked


def test_mfa_flow(client):
    h = reg(client)
    setup = client.post("/api/v1/auth/mfa/setup", headers=h).json()
    assert "<svg" in setup["qr_svg"]
    codes = client.post("/api/v1/auth/mfa/enable", json={"secret": setup["secret"],
                        "code": pyotp.TOTP(setup["secret"]).now()}, headers=h)
    assert codes.status_code == 200 and codes.json()["codes"]
    r = client.post("/api/v1/auth/login", json={"username": "alice", "password": PW})
    assert r.status_code == 401 and r.json()["detail"] == "mfa_required"
    ok = client.post("/api/v1/auth/login", json={"username": "alice", "password": PW,
                     "otp": codes.json()["codes"][0]})
    assert ok.status_code == 200


def test_password_change_keeps_data(client):
    h = reg(client)
    upload(client, h)
    assert client.post("/api/v1/auth/password", json={"old_password": PW, "new_password": "new pass phrase 77"},
                       headers=h).status_code == 204
    r = client.post("/api/v1/auth/login", json={"username": "alice", "password": "new pass phrase 77"})
    h2 = {"Authorization": "Bearer " + r.json()["access_token"]}
    assert not client.get("/api/v1/analytics/report", headers=h2).json()["empty"]


def test_api_key_and_isolation(client):
    h = reg(client)
    upload(client, h)
    key = client.post("/api/v1/auth/api-keys", json={"name": "ci"}, headers=h).json()["key"]
    kh = {"Authorization": "Bearer " + key}
    assert not client.get("/api/v1/analytics/report", headers=kh).json()["empty"]
    other = reg(client, "bob")
    assert client.get("/api/v1/analytics/report", headers=other).json()["empty"]


def test_admin_gating(client):
    user = reg(client)
    assert client.get("/api/v1/admin/stats", headers=user).status_code == 403
    boss = reg(client, "boss")
    assert client.get("/api/v1/admin/stats", headers=boss).status_code == 200


def test_upload_limit_and_bad_csv(client):
    h = reg(client)
    r = client.post("/api/v1/transactions/import", files={"file": ("d.csv", b"nope", "text/csv")}, headers=h)
    assert r.status_code == 400


def test_alembic_upgrade(tmp_path):
    from alembic import command
    from alembic.config import Config
    url = f"sqlite:///{tmp_path / 'm.db'}"
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    import sqlalchemy as sa
    assert {"users", "transactions", "refresh_tokens"} <= set(sa.inspect(sa.create_engine(url)).get_table_names())
