from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, Header
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors
from app.core.db import get_db
from app.core.models import User
from app.core.security import decode_token

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(
    db: DbSession,
    authorization: str | None = Header(default=None),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise errors.unauthorized("Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_token(token, expected_type="access")
    except JWTError:
        raise errors.unauthorized("Invalid or expired token")

    user_id = payload.get("sub")
    try:
        uid = uuid.UUID(str(user_id))
    except Exception:
        raise errors.unauthorized("Invalid token subject")

    user = (await db.execute(select(User).where(User.id == uid))).scalar_one_or_none()
    if not user or user.status != "active":
        raise errors.unauthorized("User not found or inactive")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(*roles: str):
    async def dep(user: CurrentUser) -> User:
        if user.role not in roles:
            raise errors.forbidden("Insufficient role")
        return user

    return dep


AdminUser = Annotated[User, Depends(require_role("support", "admin", "owner"))]
OwnerUser = Annotated[User, Depends(require_role("owner"))]
