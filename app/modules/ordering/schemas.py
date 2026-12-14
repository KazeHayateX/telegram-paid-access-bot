from __future__ import annotations

from pydantic import BaseModel, Field


class CreateOrderIn(BaseModel):
    product_id: str
    promo_code: str | None = None
    email: str | None = None
    phone: str | None = None
    payment_method: str = Field(default="card", pattern="^(card|sbp|saved)$")


class OrderOut(BaseModel):
    id: str
    status: str
    amount_minor: int
    discount_minor: int
    currency: str
    product_id: str
    created_at: str
