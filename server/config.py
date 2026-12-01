"""Application settings, loaded from environment variables (prefix SUBTRACK_) or a .env file."""
import secrets
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SUBTRACK_", env_file=".env", extra="ignore")

    env: str = "dev"
    database_url: str = "sqlite:///./subtrack.db"
    # Signs JWTs and wraps the per-session data key. MUST be set (and stable) in production.
    secret_key: str = ""
    access_ttl_seconds: int = 15 * 60
    refresh_ttl_seconds: int = 14 * 24 * 3600
    cors_origins: list[str] = ["http://localhost:5173"]
    cookie_secure: bool = False
    max_upload_bytes: int = 5 * 1024 * 1024
    rate_limit_per_minute: int = 120
    auth_rate_limit_per_5min: int = 20
    admin_usernames: list[str] = []
    frontend_dist: str = "frontend/dist"

    def resolved_secret(self) -> bytes:
        if self.secret_key:
            return self.secret_key.encode()
        if self.env == "prod":
            raise RuntimeError("SUBTRACK_SECRET_KEY must be set in production")
        return _dev_secret()


@lru_cache
def _dev_secret() -> bytes:
    return secrets.token_bytes(32)  # per-process: dev tokens die on restart


@lru_cache
def get_settings() -> Settings:
    return Settings()
