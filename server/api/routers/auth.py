import io

import segno
from fastapi import APIRouter, Cookie, Depends, Response
from sqlalchemy.orm import Session

from server.api.deps import Principal, auth_rate_limit, auth_service, current
from server.config import Settings, get_settings
from server.db.session import get_db
from server.repositories.repos import AuditRepo, TransactionRepo
from server.schemas.models import (ApiKeyCreate, ApiKeyCreated, ApiKeyOut, Credentials, MFAEnable, MFASetup,
                                   PasswordChange, PasswordOnly, RecoveryCodes, TokenOut, UserOut)
from server.services.auth import AuthError, AuthService

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE = "st_refresh"


def _set_cookie(resp: Response, token: str, s: Settings):
    resp.set_cookie(COOKIE, token, max_age=s.refresh_ttl_seconds, httponly=True, samesite="strict",
                    secure=s.cookie_secure, path="/api/v1/auth")


def _token_out(access: str, user, s: Settings) -> TokenOut:
    return TokenOut(access_token=access, expires_in=s.access_ttl_seconds, username=user.username, role=user.role)


@router.post("/register", response_model=TokenOut, status_code=201, dependencies=[Depends(auth_rate_limit)])
def register(body: Credentials, resp: Response, svc: AuthService = Depends(auth_service),
             s: Settings = Depends(get_settings)):
    user, dek = svc.register(body.username, body.password)
    access, refresh = svc.issue_session(user, dek)
    _set_cookie(resp, refresh, s)
    return _token_out(access, user, s)


@router.post("/login", response_model=TokenOut, dependencies=[Depends(auth_rate_limit)])
def login(body: Credentials, resp: Response, svc: AuthService = Depends(auth_service),
          s: Settings = Depends(get_settings)):
    user, dek = svc.login(body.username, body.password, body.otp)
    access, refresh = svc.issue_session(user, dek)
    _set_cookie(resp, refresh, s)
    return _token_out(access, user, s)


@router.post("/refresh", response_model=TokenOut, dependencies=[Depends(auth_rate_limit)])
def refresh(resp: Response, st_refresh: str | None = Cookie(default=None), svc: AuthService = Depends(auth_service),
            s: Settings = Depends(get_settings)):
    if not st_refresh:
        raise AuthError("No session")
    user, access, new_refresh = svc.refresh(st_refresh)
    _set_cookie(resp, new_refresh, s)
    return _token_out(access, user, s)


@router.post("/logout", status_code=204)
def logout(resp: Response, st_refresh: str | None = Cookie(default=None), svc: AuthService = Depends(auth_service)):
    svc.logout(st_refresh)
    resp.delete_cookie(COOKIE, path="/api/v1/auth")


@router.get("/me", response_model=UserOut)
def me(p: Principal = Depends(current), db: Session = Depends(get_db)):
    return UserOut(username=p.user.username, role=p.user.role, mfa_enabled=bool(p.user.mfa_blob),
                   transactions=TransactionRepo(db).count(p.user.id))


@router.post("/password", status_code=204)
def change_password(body: PasswordChange, resp: Response, p: Principal = Depends(current),
                    svc: AuthService = Depends(auth_service)):
    svc.change_password(p.user, p.dek, body.old_password, body.new_password)
    resp.delete_cookie(COOKIE, path="/api/v1/auth")


@router.post("/mfa/setup", response_model=MFASetup)
def mfa_setup(p: Principal = Depends(current), svc: AuthService = Depends(auth_service)):
    secret, uri = svc.mfa_begin(p.user)
    buf = io.BytesIO()
    segno.make(uri).save(buf, kind="svg", scale=5, border=2, xmldecl=False, svgns=True)
    return MFASetup(secret=secret, uri=uri, qr_svg=buf.getvalue().decode())


@router.post("/mfa/enable", response_model=RecoveryCodes)
def mfa_enable(body: MFAEnable, p: Principal = Depends(current), svc: AuthService = Depends(auth_service)):
    return RecoveryCodes(codes=svc.mfa_enable(p.user, p.dek, body.secret, body.code))


@router.post("/mfa/disable", status_code=204)
def mfa_disable(body: PasswordOnly, p: Principal = Depends(current), svc: AuthService = Depends(auth_service)):
    svc.mfa_disable(p.user, body.password)


@router.get("/api-keys", response_model=list[ApiKeyOut])
def list_keys(p: Principal = Depends(current), svc: AuthService = Depends(auth_service)):
    return [ApiKeyOut(id=k.id, name=k.name, prefix=k.prefix, created_at=k.created_at.isoformat(),
                      last_used_at=k.last_used_at.isoformat() if k.last_used_at else None)
            for k in svc.tokens.keys_for(p.user.id)]


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=201)
def create_key(body: ApiKeyCreate, p: Principal = Depends(current), svc: AuthService = Depends(auth_service)):
    k, raw = svc.create_api_key(p.user, p.dek, body.name)
    return ApiKeyCreated(id=k.id, name=k.name, prefix=k.prefix, created_at=k.created_at.isoformat(), key=raw)


@router.delete("/api-keys/{key_id}", status_code=204)
def delete_key(key_id: int, p: Principal = Depends(current), svc: AuthService = Depends(auth_service)):
    if not svc.tokens.delete_key(p.user.id, key_id):
        raise AuthError("Not found")


@router.post("/delete-account", status_code=204)
def delete_account(body: PasswordOnly, resp: Response, p: Principal = Depends(current),
                   svc: AuthService = Depends(auth_service), db: Session = Depends(get_db)):
    uid = p.user.id
    svc.delete_account(p.user, body.password)
    AuditRepo(db).purge_user(uid)
    resp.delete_cookie(COOKIE, path="/api/v1/auth")
