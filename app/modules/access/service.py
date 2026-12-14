from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors
from app.core.events import emit
from app.core.models import Entitlement, Order, Product, ProductAccessRule, User


def _now() -> datetime:
    return datetime.now(UTC)


def entitlement_out(e: Entitlement, product: Product | None = None) -> dict:
    return {
        "id": str(e.id),
        "user_id": str(e.user_id),
        "product_id": str(e.product_id),
        "product_title": product.title if product else None,
        "order_id": str(e.order_id) if e.order_id else None,
        "subscription_id": str(e.subscription_id) if e.subscription_id else None,
        "access_type": e.access_type,
        "status": e.status,
        "channel_id": e.channel_id,
        "invite_link": e.invite_link,
        "invite_link_expires_at": e.invite_link_expires_at.isoformat() if e.invite_link_expires_at else None,
        "granted_at": e.granted_at.isoformat() if e.granted_at else None,
        "expires_at": e.expires_at.isoformat() if e.expires_at else None,
        "revoked_at": e.revoked_at.isoformat() if e.revoked_at else None,
    }


async def list_entitlements(db: AsyncSession, user_id: uuid.UUID) -> list[dict]:
    rows = (
        await db.execute(
            select(Entitlement, Product)
            .join(Product, Product.id == Entitlement.product_id)
            .where(Entitlement.user_id == user_id)
            .order_by(Entitlement.created_at.desc())
        )
    ).all()
    return [entitlement_out(e, p) for e, p in rows]


async def grant_access_for_order(db: AsyncSession, order: Order) -> Entitlement | None:
    """Idempotent: one entitlement per order."""
    existing = (
        await db.execute(select(Entitlement).where(Entitlement.order_id == order.id))
    ).scalar_one_or_none()
    if existing:
        return existing

    product = (await db.execute(select(Product).where(Product.id == order.product_id))).scalar_one()
    rule = (
        await db.execute(select(ProductAccessRule).where(ProductAccessRule.product_id == product.id))
    ).scalar_one_or_none()

    expires_at = None
    if product.kind == "subscription" and product.period_days:
        expires_at = _now() + timedelta(days=product.period_days)

    ent = Entitlement(
        user_id=order.user_id,
        product_id=product.id,
        order_id=order.id,
        access_type=product.access_type,
        status="active",
        granted_at=_now(),
        expires_at=expires_at,
    )

    # Access-type specific provisioning. Real Telegram/channel/file delivery is done by bot/worker.
    if rule and rule.access_type == "channel":
        channel_id = (rule.config or {}).get("channel_id")
        if channel_id is not None:
            try:
                ent.channel_id = int(channel_id)
            except Exception:
                ent.channel_id = None
        # invite_link is created on demand via bot API when TELEGRAM_BOT_TOKEN is set.
    elif product.access_type == "key":
        # Key assignment should be atomic in production; simplified here.
        pass

    db.add(ent)
    await db.flush()

    order.status = "fulfilled"
    order.fulfilled_at = _now()

    await emit(
        db,
        event_type="access.granted",
        aggregate_type="entitlement",
        aggregate_id=ent.id,
        payload={
            "entitlement_id": str(ent.id),
            "user_id": str(order.user_id),
            "product_id": str(product.id),
            "access_type": ent.access_type,
            "order_id": str(order.id),
            "expires_at": ent.expires_at.isoformat() if ent.expires_at else None,
        },
    )
    return ent


async def revoke_access_for_order(db: AsyncSession, order_id: uuid.UUID, reason: str = "refund") -> Entitlement | None:
    ent = (
        await db.execute(select(Entitlement).where(Entitlement.order_id == order_id))
    ).scalar_one_or_none()
    if not ent or ent.status == "revoked":
        return ent
    ent.status = "revoked"
    ent.revoked_at = _now()
    await emit(
        db,
        event_type="access.revoked",
        aggregate_type="entitlement",
        aggregate_id=ent.id,
        payload={
            "entitlement_id": str(ent.id),
            "user_id": str(ent.user_id),
            "reason": reason,
            "order_id": str(order_id),
        },
    )
    return ent


async def regenerate_invite_link(db: AsyncSession, user_id: uuid.UUID, entitlement_id: uuid.UUID) -> dict:
    ent = (
        await db.execute(
            select(Entitlement).where(Entitlement.id == entitlement_id, Entitlement.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not ent:
        raise errors.not_found("Entitlement not found")
    if ent.status != "active":
        raise errors.conflict("Entitlement is not active")
    if ent.access_type != "channel":
        raise errors.unprocessable("Invite links are only available for channel access")

    # Real implementation creates Telegram invite link via Bot API.
    # We keep a deterministic placeholder when bot token/channel isn't configured.
    token = uuid.uuid4().hex[:10]
    ent.invite_link = ent.invite_link or f"https://t.me/+invite_{token}"
    ent.invite_link_expires_at = _now() + timedelta(hours=24)
    await db.commit()
    return {"invite_link": ent.invite_link, "expires_at": ent.invite_link_expires_at.isoformat()}
