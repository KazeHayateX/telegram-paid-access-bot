from __future__ import annotations

import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import AdminUser, DbSession
from app.core.models import Order, Payment, Product, User
from app.modules.catalog.schemas import ProductCreateIn
from app.modules.catalog.service import create_product

router = APIRouter()


@router.get("/ping")
async def admin_ping(user: AdminUser):
    return {"ok": True, "user_id": str(user.id), "role": user.role}


@router.get("/products")
async def admin_products(db: DbSession, user: AdminUser):
    rows = (await db.execute(select(Product).order_by(Product.created_at.desc()))).scalars().all()
    return {"items": [
        {
            "id": str(p.id), "slug": p.slug, "title": p.title, "kind": p.kind,
            "price_minor": p.price_minor, "currency": p.currency, "period_days": p.period_days,
            "access_type": p.access_type, "is_active": p.is_active,
        } for p in rows
    ]}


@router.post("/products", status_code=201)
async def admin_create_product(body: ProductCreateIn, db: DbSession, user: AdminUser):
    return await create_product(db, body.model_dump())


@router.get("/orders")
async def admin_orders(db: DbSession, user: AdminUser):
    rows = (await db.execute(select(Order).order_by(Order.created_at.desc()).limit(200))).scalars().all()
    return {"items": [
        {
            "id": str(o.id), "user_id": str(o.user_id), "product_id": str(o.product_id),
            "status": o.status, "amount_minor": o.amount_minor, "currency": o.currency,
            "created_at": o.created_at.isoformat() if o.created_at else None,
            "paid_at": o.paid_at.isoformat() if o.paid_at else None,
        } for o in rows
    ]}


@router.get("/users")
async def admin_users(db: DbSession, user: AdminUser):
    rows = (await db.execute(select(User).order_by(User.created_at.desc()).limit(200))).scalars().all()
    return {"items": [
        {
            "id": str(u.id), "telegram_id": u.telegram_id, "username": u.username,
            "first_name": u.first_name, "role": u.role, "status": u.status,
            "created_at": u.created_at.isoformat() if u.created_at else None,
        } for u in rows
    ]}
