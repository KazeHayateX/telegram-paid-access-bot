from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Request

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.logging import logger
from app.modules.payments.service import process_yookassa_webhook

router = APIRouter()


@router.post("/yookassa")
async def yookassa_webhook(request: Request):
    payload = await request.json()
    logger.info("webhook.yookassa.received", event=payload.get("event"))
    async with SessionLocal() as db:
        result = await process_yookassa_webhook(db, payload)
    return result


@router.post("/telegram/{secret}")
async def telegram_webhook(
    secret: str,
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
):
    expected = settings.telegram_webhook_secret
    token = x_telegram_bot_api_secret_token or secret
    if not expected or token != expected:
        raise HTTPException(status_code=401, detail="invalid webhook secret")
    update = await request.json()
    logger.info("webhook.telegram.received", update_id=update.get("update_id"))
    # Bot process handles updates; this endpoint is a safe placeholder for webhook mode.
    return {"ok": True}
