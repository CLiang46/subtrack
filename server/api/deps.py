"""FastAPI dependencies: settings, DB, auth context, rate limiting, error mapping."""
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ratelimit import RateLimiter
from server import security
from server.config import Settings, get_settings
from server.db.models import User
from server.db.session import get_db
from server.repositories.repos import UserRepo
from server.services.auth import AuthService

bearer = HTTPBearer(auto_error=False)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def limiter(request: Request, name: str, limit: int, window: float):
    store = request.app.state.limiters
    rl = store.setdefault((name, limit, window), RateLimiter(limit, window))
    ip = client_ip(request)
    if not rl.allow(ip):
        raise HTTPException(429, "Too many requests", headers={"Retry-After": str(rl.retry_after(ip))})


def rate_limit(request: Request, settings: Settings = Depends(get_settings)):
    limiter(request, "api", settings.rate_limit_per_minute, 60)


def auth_rate_limit(request: Request, settings: Settings = Depends(get_settings)):
    limiter(request, "auth", settings.auth_rate_limit_per_5min, 300)


def auth_service(request: Request, db: Session = Depends(get_db),
                 settings: Settings = Depends(get_settings)) -> AuthService:
    return AuthService(db, settings, client_ip(request))


@dataclass
class Principal:
    user: User
    dek: bytes


def current(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db),
            settings: Settings = Depends(get_settings), svc: AuthService = Depends(auth_service)) -> Principal:
    if creds is None:
        raise HTTPException(401, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    token = creds.credentials
    if token.startswith("sk_"):  # API key
        found = svc.authenticate_api_key(token)
        if found is None:
            raise HTTPException(401, "Invalid API key")
        return Principal(*found)
    try:
        claims = security.read_access_token(settings.resolved_secret(), token)
    except security.TokenError:
        raise HTTPException(401, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"})
    user = UserRepo(db).by_id(int(claims["sub"]))
    if user is None:
        raise HTTPException(401, "Unknown user")
    return Principal(user, claims["dek"])


def admin_only(p: Principal = Depends(current)) -> Principal:
    if p.user.role != "admin":
        raise HTTPException(403, "Admins only")
    return p
