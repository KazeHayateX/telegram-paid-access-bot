from __future__ import annotations

from pydantic import BaseModel, Field


class ProductOut(BaseModel):
    id: str
    slug: str
    title: str
    description: str
    kind: str
    price_minor: int
    currency: str
    period_days: int | None = None
    access_type: str
    is_active: bool


class ProductCreateIn(BaseModel):
    slug: str = Field(min_length=2, max_length=100)
    title: str = Field(min_length=2, max_length=200)
    description: str = ""
    kind: str = Field(pattern="^(one_time|subscription)$")
    price_minor: int = Field(gt=0)
    currency: str = "RUB"
    period_days: int | None = Field(default=None, gt=0)
    access_type: str = Field(pattern="^(channel|file|key)$")
    is_active: bool = True
    sort_order: int = 0
