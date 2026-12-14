from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors
from app.core.events import emit
from app.core.logging import logger
from app.core.models import Order, Payment, WebhookEvent
from app.modules.access.service import grant_access_for_order, revoke_access_for_order
from app.modules.payments.yookassa import client as yk


def _now() -> datetime:
    return datetime.now(UTC)


async def _get_payment_by_provider_id(db: AsyncSession, provider_payment_id: str) -> Payment | None:
    return (
        await db.execute(select(Payment).where(Payment.provider_payment_id == provider_payment_id))
    ).scalar_one_or_none()


async def process_yookassa_webhook(db: AsyncSession, payload: dict[str, Any]) -> dict[str, Any]:
    event = str(payload.get("event") or "")
    obj = payload.get("object") or {}
    provider_payment_id = str(obj.get("id") or "")
    if not provider_payment_id:
        raise errors.AppError(400, "validation_error", "Missing payment object.id")

    # Store raw webhook for audit/idempotency.
    external_event_id = f"{event}:{provider_payment_id}:{obj.get('status', '')}"
    existing = (
        await db.execute(
            select(WebhookEvent).where(
                WebhookEvent.provider == "yookassa",
                WebhookEvent.external_event_id == external_event_id,
            )
        )
    ).scalar_one_or_none()
    if not existing:
        db.add(WebhookEvent(provider="yookassa", external_event_id=external_event_id, payload=payload, status="received"))
        await db.flush()

    payment = await _get_payment_by_provider_id(db, provider_payment_id)
    if not payment:
        logger.warning("webhook.payment_not_found", provider_payment_id=provider_payment_id)
        await db.commit()
        return {"ok": True, "ignored": "payment_not_found"}

    # Source of truth: fetch payment from YooKassa API when configured.
    remote = obj
    if yk.enabled:
        try:
            remote = await yk.get_payment(provider_payment_id)
        except Exception:
            logger.exception("webhook.yookassa.verify_failed", provider_payment_id=provider_payment_id)
            # Keep webhook stored; caller can retry.
            raise

    status = str(remote.get("status") or "")
    amount = (remote.get("amount") or {})
    amount_value = str(amount.get("value") or "")
    currency = str(amount.get("currency") or "")
    metadata = remote.get("metadata") or {}

    # Basic integrity checks.
    expected = f"{payment.amount_minor / 100:.2f}"
    if amount_value and amount_value != expected:
        logger.error("webhook.amount_mismatch", expected=expected, got=amount_value, payment_id=str(payment.id))
        raise errors.conflict("Payment amount mismatch")
    if currency and currency != payment.currency:
        raise errors.conflict("Payment currency mismatch")
    if metadata.get("order_id") and str(metadata.get("order_id")) != str(payment.order_id):
        raise errors.conflict("Payment metadata order_id mismatch")

    order = (await db.execute(select(Order).where(Order.id == payment.order_id))).scalar_one()

    if status == "succeeded":
        if payment.status != "succeeded":
            payment.status = "succeeded"
            payment.succeeded_at = _now()
            payment.raw = remote
            pm = remote.get("payment_method") or {}
            if pm.get("id"):
                payment.payment_method_id = pm["id"]
            order.status = "paid"
            order.paid_at = _now()
            await emit(
                db,
                event_type="payment.succeeded",
                aggregate_type="payment",
                aggregate_id=payment.id,
                payload={
                    "payment_id": str(payment.id),
                    "order_id": str(order.id),
                    "user_id": str(order.user_id),
                    "product_id": str(order.product_id),
                    "amount_minor": payment.amount_minor,
                    "currency": payment.currency,
                    "provider_payment_id": payment.provider_payment_id,
                    "is_recurring": payment.is_recurring,
                },
            )
            await grant_access_for_order(db, order)
    elif status == "canceled":
        if payment.status not in {"succeeded", "refunded"}:
            payment.status = "canceled"
            payment.raw = remote
            if order.status not in {"paid", "fulfilled", "refunded"}:
                order.status = "canceled"
                order.canceled_at = _now()
            await emit(
                db,
                event_type="payment.canceled",
                aggregate_type="payment",
                aggregate_id=payment.id,
                payload={"payment_id": str(payment.id), "order_id": str(order.id), "reason": "provider_canceled"},
            )
    elif status in {"pending", "waiting_for_capture"}:
        payment.status = status
        payment.raw = remote

    # Mark webhook processed.
    if existing:
        existing.status = "processed"
        existing.processed_at = _now()
    else:
        # find the one we just inserted
        row = (
            await db.execute(
                select(WebhookEvent).where(
                    WebhookEvent.provider == "yookassa",
                    WebhookEvent.external_event_id == external_event_id,
                )
            )
        ).scalar_one()
        row.status = "processed"
        row.processed_at = _now()

    await db.commit()
    return {"ok": True, "payment_status": payment.status, "order_status": order.status}


async def mark_refund_succeeded(db: AsyncSession, provider_payment_id: str, amount_minor: int, currency: str) -> None:
    payment = await _get_payment_by_provider_id(db, provider_payment_id)
    if not payment:
        return
    payment.status = "refunded"
    order = (await db.execute(select(Order).where(Order.id == payment.order_id))).scalar_one()
    order.status = "refunded"
    await revoke_access_for_order(db, order.id, reason="refund")
    await emit(
        db,
        event_type="refund.succeeded",
        aggregate_type="payment",
        aggregate_id=payment.id,
        payload={
            "payment_id": str(payment.id),
            "order_id": str(order.id),
            "amount_minor": amount_minor,
            "currency": currency,
            "full": amount_minor >= payment.amount_minor,
        },
    )
    await db.commit()
