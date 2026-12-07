from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    base_path: str = "/surveys"
    site_name: str = "Status: Curious"
    database_path: str = "/app/data/surveys.db"
    seed_dir: str = "/app/surveys"

    admin_username: str = "admin-surveys"
    admin_api_key: str = ""
    dedup_hmac_secret: str = ""
    form_token_secret: str = ""

    # Proxy & network handling (Cloudflare is optional!)
    # "cloudflare": trust CF-Connecting-IP then X-Forwarded-For from trusted proxies
    # "reverse_proxy": trust X-Forwarded-For / X-Real-IP from trusted proxies
    # "direct": ignore forwarded headers completely; use peer socket IP
    proxy_mode: Literal["cloudflare", "reverse_proxy", "direct"] = "cloudflare"
    trusted_proxy_ips: str = "127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"

    # Security limits
    max_request_body_bytes: int = 65536
    # Authenticated owner/agent requests (full survey definitions with translations run ~70 KB)
    max_admin_request_body_bytes: int = 1_048_576
    rate_limit_submit_per_min: int = 10
    rate_limit_submit_per_hour: int = 40
    rate_limit_api_per_min: int = 120
    rate_limit_auth_fail_per_min: int = 10
    soft_duplicate_threshold: int = 2

    min_form_fill_seconds: float = 2.0
    max_form_token_age_seconds: int = 14400
    cookie_secure: str = "auto"  # "auto" | "true" | "false"

    @field_validator("base_path")
    @classmethod
    def normalize_base_path(cls, v: str) -> str:
        v = (v or "").strip()
        if not v or v == "/":
            return ""
        if not v.startswith("/"):
            v = "/" + v
        return v.rstrip("/")

    def ensure_secrets(self) -> None:
        """Fallback ephemeral secrets for local tests when env vars are unset."""
        if not self.admin_api_key:
            self.admin_api_key = os.environ.get("ADMIN_API_KEY") or secrets.token_urlsafe(32)
        if not self.dedup_hmac_secret:
            self.dedup_hmac_secret = os.environ.get("DEDUP_HMAC_SECRET") or secrets.token_urlsafe(32)
        if not self.form_token_secret:
            self.form_token_secret = os.environ.get("FORM_TOKEN_SECRET") or secrets.token_urlsafe(32)

    @property
    def db_file(self) -> Path:
        return Path(self.database_path)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_secrets()
    return settings
