from __future__ import annotations

import base64
import uuid
from typing import Any

import httpx

from app.core.config import settings


class YooKassaError(RuntimeError):
    pass


class YooKassaClient:
    def __init__(self) -> None:
        self.base = settings.yookassa_api_base.rstrip("/")
        self.shop_id = settings.yookassa_shop_id
        self.secret_key = settings.yookassa_secret_key

    @property
    def enabled(self) -> bool:
        return bool(self.shop_id and self.secret_key)

    def _headers(self, idempotence_key: str | None = None) -> dict[str, str]:
        auth = base64.b64encode(f"{self.shop_id}:{self.secret_key}".encode()).decode()
        headers = {
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/json",
        }
        if idempotence_key:
            headers["Idempotence-Key"] = idempotence_key
        return headers

    async def _request(
        self, method: str, path: str, *, json: dict[str, Any] | None = None, idempotence_key: str | None = None
    ) -> dict[str, Any]:
        if not self.enabled:
            raise YooKassaError("YooKassa is not configured (YOOKASSA_SHOP_ID/YOOKASSA_SECRET_KEY)")
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.request(
                method,
                f"{self.base}{path}",
                json=json,
                headers=self._headers(idempotence_key),
            )
        if resp.status_code >= 400:
            raise YooKassaError(f"YooKassa {resp.status_code}: {resp.text[:500]}")
        return resp.json()

    async def create_payment(
        self,
        *,
        amount_minor: int,
        currency: str,
        description: str,
        return_url: str,
        metadata: dict[str, Any],
        idempotence_key: str,
        payment_method: str = "card",
        customer_email: str | None = None,
        customer_phone: str | None = None,
        save_payment_method: bool = False,
        payment_method_id: str | None = None,
        capture: bool = True,
    ) -> dict[str, Any]:
        amount_value = f"{amount_minor / 100:.2f}"
        body: dict[str, Any] = {
            "amount": {"value": amount_value, "currency": currency},
            "capture": capture,
            "description": description[:128],
            "metadata": metadata,
            "save_payment_method": save_payment_method,
        }
        if payment_method_id:
            body["payment_method_id"] = payment_method_id
        else:
            if payment_method == "sbp":
                body["confirmation"] = {"type": "qr"}
                body["payment_method_data"] = {"type": "sbp"}
            else:
                body["confirmation"] = {"type": "redirect", "return_url": return_url}
                if payment_method == "card":
                    body["payment_method_data"] = {"type": "bank_card"}

        if settings.receipt_enabled and (customer_email or customer_phone):
            customer: dict[str, Any] = {}
            if customer_email:
                customer["email"] = customer_email
            if customer_phone:
                customer["phone"] = customer_phone
            body["receipt"] = {
                "customer": customer,
                "items": [
                    {
                        "description": description[:128],
                        "quantity": "1.00",
                        "amount": {"value": amount_value, "currency": currency},
                        "vat_code": settings.receipt_vat_code,
                        "payment_subject": settings.receipt_payment_subject,
                        "payment_mode": settings.receipt_payment_mode,
                    }
                ],
            }
        return await self._request("POST", "/payments", json=body, idempotence_key=idempotence_key)

    async def get_payment(self, payment_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/payments/{payment_id}")

    async def create_refund(
        self,
        *,
        payment_id: str,
        amount_minor: int,
        currency: str,
        idempotence_key: str,
        description: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "payment_id": payment_id,
            "amount": {"value": f"{amount_minor / 100:.2f}", "currency": currency},
        }
        if description:
            body["description"] = description[:128]
        return await self._request("POST", "/refunds", json=body, idempotence_key=idempotence_key)


client = YooKassaClient()
