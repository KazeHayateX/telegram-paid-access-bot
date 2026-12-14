from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors
from app.core.config import settings
from app.core.events import emit
from app.core.models import Order, Payment, Product, User
from app.modules.payments.yookassa import YooKassaError, client as yk


def _now() -> datetime:
    return datetime.now(UTC)


def order_out(o: Order) -> dict:
    return {
        "id": str(o.id),
        "status": o.status,
        "amount_minor": o.amount_minor,
        "discount_minor": o.discount_minor,
        "currency": o.currency,
        "product_id": str(o.product_id),
        "created_at": o.created_at.isoformat() if o.created_at else None,
        "paid_at": o.paid_at.isoformat() if o.paid_at else None,
    }


async def get_active_product(db: AsyncSession, product_id: uuid.UUID) -> Product:
    p = (
        await db.execute(
            select(Product).where(Product.id == product_id, Product.is_active.is_(True), Product.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if not p:
        raise errors.not_found("Product not found")
    return p


async def create_order_and_payment(
    db: AsyncSession,
    *,
    user: User,
    product_id: uuid.UUID,
    idempotency_key: str,
    payment_method: str,
    customer_email: str | None,
    customer_phone: str | None,
    promo_code: str | None = None,  # P1: apply later
) -> dict:
    existing = (
        await db.execute(
            select(Order).where(Order.user_id == user.id, Order.idempotency_key == idempotency_key)
        )
    ).scalar_one_or_none()
    if existing:
        payment = (
            await db.execute(
                select(Payment).where(Payment.order_id == existing.id).order_by(Payment.created_at.desc())
            )
        ).scalars().first()
        return {
            "order": order_out(existing),
            "payment": _payment_out(payment) if payment else None,
        }

    product = await get_active_product(db, product_id)
    amount_minor = product.price_minor  # promo discounts: P1
    discount_minor = 0

    order = Order(
        user_id=user.id,
        product_id=product.id,
        status="pending",
        amount_minor=amount_minor,
        discount_minor=discount_minor,
        currency=product.currency,
        customer_email=customer_email,
        customer_phone=customer_phone,
        idempotency_key=idempotency_key,
    )
    db.add(order)
    await db.flush()

    payment = Payment(
        order_id=order.id,
        provider="yookassa",
        status="pending",
        amount_minor=amount_minor,
        currency=product.currency,
        idempotence_key=str(uuid.uuid4()),
        is_recurring=(product.kind == "subscription"),
    )
    db.add(payment)
    await db.flush()

    await emit(
        db,
        event_type="order.created",
        aggregate_type="order",
        aggregate_id=order.id,
        payload={
            "order_id": str(order.id),
            "user_id": str(user.id),
            "product_id": str(product.id),
            "amount_minor": amount_minor,
            "currency": product.currency,
        },
    )

    confirmation_url = None
    confirmation_type = "redirect"
    qr_data = None
    provider_payload: dict = {}

    if yk.enabled:
        try:
            provider_payload = await yk.create_payment(
                amount_minor=amount_minor,
                currency=product.currency,
                description=product.title,
                return_url=settings.yookassa_return_url,
                metadata={"order_id": str(order.id), "payment_id": str(payment.id), "user_id": str(user.id)},
                idempotence_key=payment.idempotence_key,
                payment_method=payment_method,
                customer_email=customer_email,
                customer_phone=customer_phone,
                save_payment_method=(product.kind == "subscription"),
                capture=settings.yookassa_capture,
            )
            payment.provider_payment_id = provider_payload.get("id")
            payment.raw = provider_payload
            confirmation = provider_payload.get("confirmation") or {}
            confirmation_url = confirmation.get("confirmation_url")
            confirmation_type = confirmation.get("type", "redirect")
            qr_data = confirmation.get("confirmation_data")
            payment.confirmation_url = confirmation_url or qr_data
            await emit(
                db,
                event_type="payment.created",
                aggregate_type="payment",
                aggregate_id=payment.id,
                payload={
                    "payment_id": str(payment.id),
                    "order_id": str(order.id),
                    "user_id": str(user.id),
                    "amount_minor": amount_minor,
                    "currency": product.currency,
                    "provider": "yookassa",
                    "provider_payment_id": payment.provider_payment_id,
                },
            )
        except YooKassaError as e:
            # Keep order created so user can retry; surface error.
            await db.commit()
            raise errors.AppError(502, "provider_error", str(e))
    else:
        # Local dev without YooKassa: keep pending order/payment, no external call.
        payment.raw = {"mode": "stub", "note": "YooKassa not configured"}

    await db.commit()
    await db.refresh(order)
    await db.refresh(payment)

    return {
        "order": order_out(order),
        "payment": {
            **_payment_out(payment),
            "confirmation_type": confirmation_type,
            "qr_data": qr_data,
        },
    }


def _payment_out(p: Payment | None) -> dict | None:
    if not p:
        return None
    return {
        "id": str(p.id),
        "status": p.status,
        "amount_minor": p.amount_minor,
        "currency": p.currency,
        "confirmation_url": p.confirmation_url,
        "provider_payment_id": p.provider_payment_id,
    }


async def list_user_orders(db: AsyncSession, user_id: uuid.UUID) -> list[dict]:
    rows = (
        await db.execute(select(Order).where(Order.user_id == user_id).order_by(Order.created_at.desc()).limit(100))
    ).scalars().all()
    return [order_out(o) for o in rows]


async def get_user_order(db: AsyncSession, user_id: uuid.UUID, order_id: uuid.UUID) -> dict:
    o = (
        await db.execute(select(Order).where(Order.id == order_id, Order.user_id == user_id))
    ).scalar_one_or_none()
    if not o:
        raise errors.not_found("Order not found")
    payments = (
        await db.execute(select(Payment).where(Payment.order_id == o.id).order_by(Payment.created_at.desc()))
    ).scalars().all()
    return {**order_out(o), "payments": [_payment_out(p) for p in payments]}


async def cancel_order(db: AsyncSession, user: User, order_id: uuid.UUID) -> dict:
    o = (
        await db.execute(select(Order).where(Order.id == order_id, Order.user_id == user.id))
    ).scalar_one_or_none()
    if not o:
        raise errors.not_found("Order not found")
    if o.status in {"paid", "fulfilled", "refunded"}:
        raise errors.conflict("Cannot cancel paid order")
    o.status = "canceled"
    o.canceled_at = _now()
    await emit(
        db,
        event_type="order.canceled",
        aggregate_type="order",
        aggregate_id=o.id,
        payload={"order_id": str(o.id), "reason": "user_canceled"},
    )
    await db.commit()
    return order_out(o)
