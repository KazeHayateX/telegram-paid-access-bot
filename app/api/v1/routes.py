from __future__ import annotations

import uuid

from fastapi import APIRouter, Header

from app.api.deps import CurrentUser, DbSession
from app.core import errors
from app.modules.catalog.schemas import ProductOut
from app.modules.catalog.service import get_product_by_slug, list_active_products
from app.modules.identity.schemas import AuthResponse, RefreshIn, TelegramAuthIn, TokenPairOut
from app.modules.identity.service import auth_via_telegram, logout, refresh_tokens
from app.modules.ordering.schemas import CreateOrderIn
from app.modules.ordering.service import cancel_order, create_order_and_payment, get_user_order, list_user_orders
from app.modules.access.service import list_entitlements, regenerate_invite_link

router = APIRouter()


# --- Auth ---

@router.post("/auth/telegram", response_model=AuthResponse)
async def auth_telegram(body: TelegramAuthIn, db: DbSession):
    return await auth_via_telegram(db, body.init_data)


@router.post("/auth/refresh", response_model=TokenPairOut)
async def auth_refresh(body: RefreshIn):
    return await refresh_tokens(body.refresh_token)


@router.post("/auth/logout", status_code=204)
async def auth_logout(body: RefreshIn):
    await logout(body.refresh_token)
    return None


@router.get("/me")
async def me(user: CurrentUser):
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
        "locale": user.locale,
        "consent_at": user.consent_at,
    }


# --- Catalog ---

@router.get("/products")
async def products(db: DbSession):
    return {"items": await list_active_products(db), "next_cursor": None}


@router.get("/products/{slug}")
async def product_detail(slug: str, db: DbSession):
    return await get_product_by_slug(db, slug)


# --- Orders ---

@router.post("/orders", status_code=201)
async def create_order(
    body: CreateOrderIn,
    db: DbSession,
    user: CurrentUser,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    if not idempotency_key:
        raise errors.AppError(400, "validation_error", "Idempotency-Key header is required")
    try:
        product_id = uuid.UUID(body.product_id)
    except Exception:
        raise errors.AppError(400, "validation_error", "Invalid product_id")
    return await create_order_and_payment(
        db,
        user=user,
        product_id=product_id,
        idempotency_key=idempotency_key,
        payment_method=body.payment_method,
        customer_email=body.email,
        customer_phone=body.phone,
        promo_code=body.promo_code,
    )


@router.get("/orders")
async def my_orders(db: DbSession, user: CurrentUser):
    return {"items": await list_user_orders(db, user.id)}


@router.get("/orders/{order_id}")
async def my_order(order_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return await get_user_order(db, user.id, order_id)


@router.post("/orders/{order_id}/cancel")
async def my_order_cancel(order_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return await cancel_order(db, user, order_id)


# --- Entitlements ---

@router.get("/entitlements")
async def my_entitlements(db: DbSession, user: CurrentUser):
    return {"items": await list_entitlements(db, user.id)}


@router.post("/entitlements/{entitlement_id}/link")
async def entitlement_link(entitlement_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return await regenerate_invite_link(db, user.id, entitlement_id)
