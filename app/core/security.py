from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl

from jose import JWTError, jwt

from app.core.config import settings


def _utcnow() -> datetime:
    return datetime.now(UTC)


def create_access_token(subject: str, role: str, extra: dict[str, Any] | None = None) -> str:
    now = _utcnow()
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=settings.jwt_access_ttl_seconds)).timestamp()),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def create_refresh_token(subject: str, role: str, jti: str) -> str:
    now = _utcnow()
    payload = {
        "sub": subject,
        "role": role,
        "type": "refresh",
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=settings.jwt_refresh_ttl_seconds)).timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str, expected_type: str | None = None) -> dict[str, Any]:
    payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    if expected_type and payload.get("type") != expected_type:
        raise JWTError("invalid token type")
    return payload


@dataclass
class TelegramAuthData:
    user_id: int
    username: str | None
    first_name: str | None
    last_name: str | None
    auth_date: int
    raw_user: dict[str, Any]


def verify_telegram_init_data(init_data: str, *, max_age_seconds: int = 86400) -> TelegramAuthData:
    """Verify Telegram Mini App initData.

    See https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
    """
    if not settings.telegram_bot_token:
        raise ValueError("TELEGRAM_BOT_TOKEN is not configured")

    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        raise ValueError("hash missing")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", settings.telegram_bot_token.encode(), hashlib.sha256).digest()
    calculated = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received_hash):
        raise ValueError("invalid initData hash")

    auth_date = int(pairs.get("auth_date", "0"))
    if max_age_seconds and (int(time.time()) - auth_date) > max_age_seconds:
        raise ValueError("initData expired")

    raw_user = json.loads(pairs.get("user", "{}"))
    user_id = int(raw_user.get("id"))
    if not user_id:
        raise ValueError("telegram user id missing")
    return TelegramAuthData(
        user_id=user_id,
        username=raw_user.get("username"),
        first_name=raw_user.get("first_name"),
        last_name=raw_user.get("last_name"),
        auth_date=auth_date,
        raw_user=raw_user,
    )
