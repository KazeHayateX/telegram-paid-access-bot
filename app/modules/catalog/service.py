from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors
from app.core.models import Product


def product_out(p: Product) -> dict:
    return {
        "id": str(p.id),
        "slug": p.slug,
        "title": p.title,
        "description": p.description,
        "kind": p.kind,
        "price_minor": p.price_minor,
        "currency": p.currency,
        "period_days": p.period_days,
        "access_type": p.access_type,
        "is_active": p.is_active,
    }


async def list_active_products(db: AsyncSession) -> list[dict]:
    rows = (
        await db.execute(
            select(Product)
            .where(Product.is_active.is_(True), Product.deleted_at.is_(None))
            .order_by(Product.sort_order.asc(), Product.created_at.desc())
        )
    ).scalars().all()
    return [product_out(p) for p in rows]


async def get_product_by_slug(db: AsyncSession, slug: str) -> dict:
    p = (
        await db.execute(
            select(Product).where(Product.slug == slug, Product.deleted_at.is_(None), Product.is_active.is_(True))
        )
    ).scalar_one_or_none()
    if not p:
        raise errors.not_found("Product not found")
    return product_out(p)


async def create_product(db: AsyncSession, data: dict) -> dict:
    if data["kind"] == "subscription" and not data.get("period_days"):
        raise errors.unprocessable("period_days is required for subscription")
    exists = (await db.execute(select(Product.id).where(Product.slug == data["slug"]))).scalar_one_or_none()
    if exists:
        raise errors.conflict("Product slug already exists")
    p = Product(**data)
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return product_out(p)
