from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.models import Product, ProductAccessRule

PRODUCTS = [
    {
        "slug": "private-community-month",
        "title": "Закрытое комьюнити — 1 месяц",
        "description": "Доступ в закрытый Telegram-канал и чат участников на 30 дней. Новые материалы, разборы, обновления и поддержка внутри сообщества.",
        "kind": "subscription",
        "price_minor": 99000,
        "currency": "RUB",
        "period_days": 30,
        "access_type": "channel",
        "is_active": True,
        "sort_order": 10,
        "metadata": {
            "emoji": "🔐",
            "image_url": "https://images.unsplash.com/photo-1522071820081-009f0129c71c?auto=format&fit=crop&w=1200&h=800&q=80",
            "badge": "Хит",
        },
    },
    {
        "slug": "private-community-3-months",
        "title": "Закрытое комьюнити — 3 месяца",
        "description": "Выгодный доступ на 90 дней: канал + чат, эксклюзивные материалы и приоритетные ответы. Подходит тем, кто хочет результат без пауз.",
        "kind": "subscription",
        "price_minor": 249000,
        "currency": "RUB",
        "period_days": 90,
        "access_type": "channel",
        "is_active": True,
        "sort_order": 20,
        "metadata": {
            "emoji": "🚀",
            "image_url": "https://images.unsplash.com/photo-1521737604893-d14cc237f11d?auto=format&fit=crop&w=1200&h=800&q=80",
            "badge": "Выгодно",
        },
    },
    {
        "slug": "pro-template-pack",
        "title": "Пакет PRO-шаблонов",
        "description": "Готовые шаблоны и чек-листы для быстрого запуска: структура, примеры и понятная инструкция. Экономит часы ручной работы.",
        "kind": "one_time",
        "price_minor": 149000,
        "currency": "RUB",
        "period_days": None,
        "access_type": "file",
        "is_active": True,
        "sort_order": 30,
        "metadata": {
            "emoji": "📁",
            "image_url": "https://images.unsplash.com/photo-1454165804606-c3d57bc86b40?auto=format&fit=crop&w=1200&h=800&q=80",
            "badge": "Цифровой товар",
        },
    },
    {
        "slug": "ai-prompts-library",
        "title": "Библиотека AI-промптов",
        "description": "Подборка рабочих промптов для контента, продаж, поддержки и аналитики. Удобно адаптировать под свой проект.",
        "kind": "one_time",
        "price_minor": 79000,
        "currency": "RUB",
        "period_days": None,
        "access_type": "file",
        "is_active": True,
        "sort_order": 40,
        "metadata": {
            "emoji": "🤖",
            "image_url": "https://images.unsplash.com/photo-1677442136019-21780ecad995?auto=format&fit=crop&w=1200&h=800&q=80",
            "badge": "Новинка",
        },
    },
    {
        "slug": "personal-consultation",
        "title": "Личная консультация",
        "description": "Разбор вашей задачи и план действий. После оплаты вы получаете инструкцию по записи и подтверждение доступа.",
        "kind": "one_time",
        "price_minor": 299000,
        "currency": "RUB",
        "period_days": None,
        "access_type": "file",
        "is_active": True,
        "sort_order": 50,
        "metadata": {
            "emoji": "💬",
            "image_url": "https://images.unsplash.com/photo-1516321318423-f06f85e504b3?auto=format&fit=crop&w=1200&h=800&q=80",
            "badge": "Премиум",
        },
    },
    {
        "slug": "license-key-starter",
        "title": "Лицензия Starter",
        "description": "Лицензионный ключ для доступа к продукту/функциям. Подходит для старта и индивидуального использования.",
        "kind": "one_time",
        "price_minor": 199000,
        "currency": "RUB",
        "period_days": None,
        "access_type": "key",
        "is_active": True,
        "sort_order": 60,
        "metadata": {
            "emoji": "🗝️",
            "image_url": "https://images.unsplash.com/photo-1555949963-aa79dcee981c?auto=format&fit=crop&w=1200&h=800&q=80",
            "badge": "Ключ",
        },
    },
]


async def main() -> None:
    created = 0
    updated = 0
    async with SessionLocal() as db:
        for data in PRODUCTS:
            slug = data["slug"]
            p = (await db.execute(select(Product).where(Product.slug == slug))).scalar_one_or_none()
            if p:
                for k, v in data.items():
                    if k == "metadata":
                        p.meta = v
                    else:
                        setattr(p, k, v)
                rule = (await db.execute(select(ProductAccessRule).where(ProductAccessRule.product_id == p.id))).scalar_one_or_none()
                if not rule:
                    db.add(ProductAccessRule(product_id=p.id, access_type=p.access_type, config={}))
                else:
                    rule.access_type = p.access_type
                updated += 1
                print(f"updated: {slug}")
            else:
                meta = data.pop("metadata", {})
                p = Product(**data, meta=meta)
                db.add(p)
                await db.flush()
                db.add(ProductAccessRule(product_id=p.id, access_type=p.access_type, config={}))
                created += 1
                print(f"created: {slug}")
        await db.commit()
    print(f"seed done: created={created} updated={updated}")


if __name__ == "__main__":
    asyncio.run(main())
