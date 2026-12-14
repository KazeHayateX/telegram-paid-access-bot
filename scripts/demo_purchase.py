from __future__ import annotations

import asyncio
import json
import uuid

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.models import Entitlement, Order, Payment, Product, User
from app.modules.access.service import grant_access_for_order


async def main() -> None:
    # Creates a local demo purchase (no YooKassa) so you can see "My purchases" flow.
    async with SessionLocal() as db:
        user = (await db.execute(select(User).order_by(User.created_at.desc()).limit(1))).scalar_one_or_none()
        product = (await db.execute(select(Product).where(Product.is_active.is_(True)).order_by(Product.sort_order.asc()).limit(1))).scalar_one_or_none()
        if not user or not product:
            print("Need at least 1 user and 1 product. Start bot (/start) and run seed first.")
            return
        order = Order(
            user_id=user.id,
            product_id=product.id,
            status="paid",
            amount_minor=product.price_minor,
            discount_minor=0,
            currency=product.currency,
            idempotency_key=f"demo:{uuid.uuid4()}",
            paid_at=__import__('datetime').datetime.now(__import__('datetime').timezone.utc),
        )
        db.add(order)
        await db.flush()
        payment = Payment(
            order_id=order.id,
            provider="demo",
            status="succeeded",
            amount_minor=product.price_minor,
            currency=product.currency,
            idempotence_key=str(uuid.uuid4()),
            is_recurring=False,
            raw={"mode": "demo"},
            succeeded_at=__import__('datetime').datetime.now(__import__('datetime').timezone.utc),
        )
        db.add(payment)
        await db.flush()
        ent = await grant_access_for_order(db, order)
        await db.commit()
        print(json.dumps({"ok": True, "order_id": str(order.id), "entitlement_id": str(ent.id) if ent else None}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
