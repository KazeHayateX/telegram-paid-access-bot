from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["local", "staging", "production"] = "local"
    app_name: str = "Paid Access"
    app_brand: str = "GateKey"
    app_base_url: str = "http://localhost:8000"
    app_timezone: str = "Europe/Moscow"
    secret_key: str = Field(default="change-me-32-bytes-minimum-secret-key", min_length=32)
    log_level: str = "INFO"

    jwt_algorithm: str = "HS256"
    jwt_access_ttl_seconds: int = 900
    jwt_refresh_ttl_seconds: int = 60 * 60 * 24 * 30

    postgres_dsn: str = "postgresql+asyncpg://paid_access:paid_access@localhost:5432/paid_access"
    postgres_pool_size: int = 10
    postgres_max_overflow: int = 10

    redis_url: str = "redis://localhost:6379/0"

    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_topic: str = "paid-access.events.v1"
    kafka_dlq_topic: str = "paid-access.events.v1.dlq"
    kafka_consumer_group: str = "worker"
    kafka_partitions: int = 12

    telegram_bot_token: str = ""
    telegram_webhook_secret: str = "change-me-telegram-webhook-secret"
    telegram_admin_chat_id: str = ""
    telegram_admin_ids: str = ""  # comma-separated telegram user ids
    telegram_api_base: str = "https://api.telegram.org"
    telegram_bot_username: str = ""
    support_username: str = ""  # e.g. @your_support
    support_url: str = ""

    yookassa_shop_id: str = ""
    yookassa_secret_key: str = ""
    yookassa_return_url: str = "http://localhost:8000/payment/result"
    yookassa_webhook_allowed_ips: str = ""
    yookassa_capture: bool = True
    yookassa_api_base: str = "https://api.yookassa.ru/v3"

    receipt_enabled: bool = False
    receipt_vat_code: int = 1
    receipt_payment_subject: str = "service"
    receipt_payment_mode: str = "full_prepayment"

    sms_provider: str = "stub"
    sms_provider_api_key: str = ""
    otp_ttl_seconds: int = 300
    otp_max_attempts: int = 5

    admin_email: str = "admin@example.com"
    admin_password_hash: str = ""
    totp_issuer: str = "PaidAccess"
    session_ttl_seconds: int = 60 * 60 * 8

    sentry_dsn: str = ""
    prometheus_enabled: bool = True
    otel_exporter_otlp_endpoint: str = ""

    vite_api_url: str = "http://localhost:8000"

    @property
    def yookassa_enabled(self) -> bool:
        return bool(self.yookassa_shop_id and self.yookassa_secret_key)

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token)

    @property
    def admin_ids(self) -> set[int]:
        ids: set[int] = set()
        for part in (self.telegram_admin_ids or "").replace(";", ",").split(","):
            part = part.strip()
            if part.isdigit():
                ids.add(int(part))
        return ids


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
