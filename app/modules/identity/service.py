from __future__ import annotations

import uuid

from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors
from app.core.config import settings
from app.core.models import User
from app.core.redis import redis
from app.core.security import (
    TelegramAuthData,
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_telegram_init_data,
)


def _refresh_key(jti: str) -> str:
    return f"refresh:{jti}"


def _user_out(user: User) -> dict:
    return {
        "id": str(user.id),
        "telegram_id": user.telegram_id,
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "phone": user.phone,
        "email": user.email,
        "role": user.role,
        "status": user.status,
    }


async def issue_tokens(user: User) -> dict:
    access = create_access_token(str(user.id), user.role)
    jti = str(uuid.uuid4())
    refresh = create_refresh_token(str(user.id), user.role, jti)
    try:
        await redis.setex(_refresh_key(jti), settings.jwt_refresh_ttl_seconds, str(user.id))
    except Exception:
        # Redis is optional in local bootstrap; refresh validation will fall back to JWT-only.
        pass
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": settings.jwt_access_ttl_seconds,
        "user": _user_out(user),
    }


async def upsert_telegram_user(db: AsyncSession, data: TelegramAuthData) -> User:
    user = (await db.execute(select(User).where(User.telegram_id == data.user_id))).scalar_one_or_none()
    if user:
        user.username = data.username
        user.first_name = data.first_name
        user.last_name = data.last_name
        if user.status == "deleted":
            user.status = "active"
    else:
        user = User(
            telegram_id=data.user_id,
            username=data.username,
            first_name=data.first_name,
            last_name=data.last_name,
            role="user",
            status="active",
        )
        db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def auth_via_telegram(db: AsyncSession, init_data: str) -> dict:
    try:
        data = verify_telegram_init_data(init_data)
    except Exception as e:
        raise errors.unauthorized(f"Invalid Telegram initData: {e}")
    user = await upsert_telegram_user(db, data)
    return await issue_tokens(user)


async def refresh_tokens(refresh_token: str) -> dict:
    try:
        payload = decode_token(refresh_token, expected_type="refresh")
    except JWTError:
        raise errors.unauthorized("Invalid refresh token")

    jti = str(payload.get("jti") or "")
    sub = str(payload.get("sub") or "")
    role = str(payload.get("role") or "user")
    if not jti or not sub:
        raise errors.unauthorized("Invalid refresh token")

    try:
        stored = await redis.get(_refresh_key(jti))
        if stored is None:
            # If Redis lost state in local bootstrap, allow JWT-valid refresh token.
            pass
        elif stored != sub:
            raise errors.unauthorized("Refresh token revoked")
        else:
            await redis.delete(_refresh_key(jti))
    except errors.AppError:
        raise
    except Exception:
        pass

    # Minimal token refresh without DB round-trip; caller can fetch /me.
    access = create_access_token(sub, role)
    new_jti = str(uuid.uuid4())
    new_refresh = create_refresh_token(sub, role, new_jti)
    try:
        await redis.setex(_refresh_key(new_jti), settings.jwt_refresh_ttl_seconds, sub)
    except Exception:
        pass
    return {
        "access_token": access,
        "refresh_token": new_refresh,
        "token_type": "bearer",
        "expires_in": settings.jwt_access_ttl_seconds,
    }


async def logout(refresh_token: str) -> None:
    try:
        payload = decode_token(refresh_token, expected_type="refresh")
    except JWTError:
        return
    jti = payload.get("jti")
    if jti:
        try:
            await redis.delete(_refresh_key(str(jti)))
        except Exception:
            pass
