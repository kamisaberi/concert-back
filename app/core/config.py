"""Application settings loaded from environment / `.env`.

The same code runs against SQLite locally and PostgreSQL in development by
changing :data:`Settings.database_url` only — no business logic changes.
"""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── app ──────────────────────────────────────────────────────────────
    app_name: str = "Aryotik API"
    app_description: str = (
        "Bilingual (Persian / English) entertainment & event ticketing "
        "marketplace API."
    )
    api_v1_prefix: str = "/api/v1"
    environment: str = "development"  # development | staging | production | test
    debug: bool = True

    # ── database ─────────────────────────────────────────────────────────
    database_url: str = "sqlite+aiosqlite:///./aryotik.db"
    auto_create_tables: bool = True
    seed_on_startup: bool = True

    # ── http ─────────────────────────────────────────────────────────────
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # ── security ─────────────────────────────────────────────────────────
    secret_key: str = "dev-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 120
    refresh_token_expire_days: int = 30
    password_pbkdf2_iterations: int = 260_000

    # ── booking / money ──────────────────────────────────────────────────
    reservation_ttl_seconds: int = 600
    release_task_interval_seconds: int = 30
    service_fee_rate: float = 0.03
    default_commission_rate: float = 15.0

    # ── integrations (mocked locally) ────────────────────────────────────
    demo_otp_code: str = "1234"
    sms_provider: str = "console"
    shaparak_mock: bool = True
    frontend_base_url: str = "http://localhost:3000"
    backend_base_url: str = "http://localhost:8000"

    # ── derived helpers ──────────────────────────────────────────────────
    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
