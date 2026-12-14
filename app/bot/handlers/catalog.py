from __future__ import annotations

import uuid

from aiogram import F, Router
from aiogram.types import CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import func, select

from app.core.config import settings
from app.bot.ui import safe_edit
from app.core.db import SessionLocal
from app.core.models import Entitlement, Order, Payment, Product, User
from app.modules.ordering.service import create_order_and_payment
from app.modules.payments.service import process_yookassa_webhook
from app.modules.payments.yookassa import client as yk

router = Router()

ACCESS_LABELS = {
    "channel": "Закрытый канал/чат",
    "file": "Цифровой файл/материал",
    "key": "Лицензионный ключ",
}

STATUS_LABELS = {
    "pending": "⏳ Ожидает оплаты",
    "paid": "✅ Оплачен",
    "fulfilled": "✅ Доступ выдан",
    "canceled": "❌ Отменён",
    "refunded": "↩️ Возврат",
    "failed": "⚠️ Ошибка",
    "active": "✅ Активен",
    "expired": "⌛ Истёк",
    "revoked": "⛔ Отозван",
}


def _money(amount_minor: int, currency: str = "RUB") -> str:
    if currency == "RUB":
        value = amount_minor / 100
        return f"{value:,.0f} ₽".replace(",", " ")
    return f"{amount_minor / 100:.2f} {currency}"


def _period_text(product: Product) -> str:
    if product.kind != "subscription" or not product.period_days:
        return "Разовая покупка"
    days = product.period_days
    if days == 30:
        return "Подписка на 30 дней"
    return f"Подписка на {days} дн."


def _product_short(p: Product) -> str:
    base = (p.description or "").strip().replace("\n", " ")
    if len(base) > 90:
        base = base[:87].rstrip() + "..."
    meta = f"{_period_text(p)} • {ACCESS_LABELS.get(p.access_type, p.access_type)}"
    return f"{base}\n{meta}" if base else meta


def _product_caption(p: Product) -> str:
    meta = p.meta or {}
    emoji = meta.get("emoji") or "✨"
    return (
        f"{emoji} <b>{p.title}</b>\n\n"
        f"{(p.description or '').strip()}\n\n"
        f"• Формат: {_period_text(p)}\n"
        f"• Доступ: {ACCESS_LABELS.get(p.access_type, p.access_type)}\n"
        f"• Цена: <b>{_money(p.price_minor, p.currency)}</b>\n\n"
        "После оплаты доступ выдаётся автоматически. Оплата проходит через YooKassa."
    )


async def _ensure_user(tg_user) -> User:
    async with SessionLocal() as db:
        user = (await db.execute(select(User).where(User.telegram_id == tg_user.id))).scalar_one_or_none()
        if user:
            user.username = tg_user.username
            user.first_name = tg_user.first_name
            user.last_name = tg_user.last_name
        else:
            user = User(
                telegram_id=tg_user.id,
                username=tg_user.username,
                first_name=tg_user.first_name,
                last_name=tg_user.last_name,
                role="user",
                status="active",
            )
            db.add(user)
        await db.commit()
        await db.refresh(user)
        return user


async def _sync_pending_payments_for_user(user_id: uuid.UUID) -> int:
    """Poll YooKassa for pending payments (fallback when webhook can't reach localhost)."""
    if not yk.enabled:
        return 0
    updated = 0
    async with SessionLocal() as db:
        rows = (
            await db.execute(
                select(Payment)
                .join(Order, Order.id == Payment.order_id)
                .where(Order.user_id == user_id, Payment.status == "pending", Payment.provider_payment_id.is_not(None))
                .order_by(Payment.created_at.desc())
                .limit(20)
            )
        ).scalars().all()
    for p in rows:
        try:
            remote = await yk.get_payment(p.provider_payment_id)
            status = remote.get("status")
            if status in {"succeeded", "canceled", "waiting_for_capture"}:
                async with SessionLocal() as db:
                    await process_yookassa_webhook(
                        db,
                        {"event": f"payment.{status}", "object": {"id": p.provider_payment_id, "status": status}},
                    )
                if status == "succeeded":
                    updated += 1
        except Exception:
            continue
    return updated


def _catalog_kb(products: list[Product]):
    kb = InlineKeyboardBuilder()
    for p in products:
        meta = p.meta or {}
        emoji = meta.get("emoji") or "•"
        kb.button(text=f"{emoji} {p.title} — {_money(p.price_minor, p.currency)}", callback_data=f"p:{p.id}")
    kb.button(text="🏠 В меню", callback_data="home")
    kb.adjust(1)
    return kb.as_markup()


@router.callback_query(F.data == "catalog")
async def catalog(cb: CallbackQuery) -> None:
    async with SessionLocal() as db:
        products = (
            await db.execute(
                select(Product)
                .where(Product.is_active.is_(True), Product.deleted_at.is_(None))
                .order_by(Product.sort_order.asc(), Product.created_at.desc())
            )
        ).scalars().all()

    if not products:
        kb = InlineKeyboardBuilder()
        kb.button(text="🏠 В меню", callback_data="home")
        if cb.message:
            await cb.message.edit_text("Пока нет доступных товаров. Загляните позже.", reply_markup=kb.as_markup())
        await cb.answer()
        return

    lines = ["<b>Каталог</b>\n", "Выберите продукт — после оплаты доступ придёт автоматически.\n"]
    for p in products[:8]:
        meta = p.meta or {}
        emoji = meta.get("emoji") or "•"
        lines.append(f"{emoji} <b>{p.title}</b> — {_money(p.price_minor, p.currency)}\n{_product_short(p)}\n")

    if cb.message:
        await safe_edit(cb, "\n".join(lines), reply_markup=_catalog_kb(products))
    await cb.answer()


@router.callback_query(F.data.startswith("p:"))
async def product_card(cb: CallbackQuery) -> None:
    product_id = uuid.UUID(cb.data.split(":", 1)[1])
    async with SessionLocal() as db:
        p = (await db.execute(select(Product).where(Product.id == product_id))).scalar_one_or_none()
    if not p or not p.is_active:
        await cb.answer("Товар не найден", show_alert=True)
        return

    kb = InlineKeyboardBuilder()
    kb.button(text="💳 Купить", callback_data=f"buy:{p.id}")
    kb.button(text="⬅️ В каталог", callback_data="catalog")
    kb.adjust(1)

    meta = p.meta or {}
    image_url = meta.get("image_url")
    caption = _product_caption(p)
    if cb.message and image_url:
        try:
            await cb.message.delete()
        except Exception:
            pass
        await cb.message.answer_photo(photo=image_url, caption=caption, reply_markup=kb.as_markup())
        await cb.answer()
        return

    await safe_edit(cb, caption, reply_markup=kb.as_markup())
    await cb.answer()


@router.callback_query(F.data.startswith("buy:"))
async def buy(cb: CallbackQuery) -> None:
    product_id = uuid.UUID(cb.data.split(":", 1)[1])
    user = await _ensure_user(cb.from_user)

    async with SessionLocal() as db:
        result = await create_order_and_payment(
            db,
            user=user,
            product_id=product_id,
            idempotency_key=f"tg:{cb.from_user.id}:{product_id}:{uuid.uuid4().hex[:10]}",
            payment_method="card",
            customer_email=None,
            customer_phone=user.phone,
            promo_code=None,
        )

    order = result["order"]
    payment = result["payment"] or {}
    confirm = payment.get("confirmation_url")
    kb = InlineKeyboardBuilder()
    if confirm:
        kb.button(text="💳 Перейти к оплате", url=confirm)
    kb.button(text="🔄 Проверить оплату", callback_data=f"check:{order['id']}")
    kb.button(text="⬅️ В каталог", callback_data="catalog")
    kb.adjust(1)

    msg = (
        "<b>Заказ создан</b> ✅\n\n"
        f"Сумма: <b>{_money(order['amount_minor'], order['currency'])}</b>\n"
        f"Статус: {STATUS_LABELS.get(order['status'], order['status'])}\n"
        f"Номер заказа: <code>{order['id'][:8]}</code>\n\n"
    )
    if not confirm:
        msg += "Оплата через YooKassa сейчас не настроена (нет ссылки на оплату). Напишите в поддержку."
    else:
        msg += "Нажмите «Перейти к оплате». После оплаты вернитесь в бот и нажмите «Проверить оплату»."
    if cb.message:
        await safe_edit(cb, msg, reply_markup=kb.as_markup())
    await cb.answer()


@router.callback_query(F.data.startswith("check:"))
async def check_order(cb: CallbackQuery) -> None:
    order_id = uuid.UUID(cb.data.split(":", 1)[1])
    async with SessionLocal() as db:
        order = (await db.execute(select(Order).where(Order.id == order_id))).scalar_one_or_none()
    if not order:
        await cb.answer("Заказ не найден", show_alert=True)
        return

    await _sync_pending_payments_for_user(order.user_id)

    async with SessionLocal() as db:
        order = (await db.execute(select(Order).where(Order.id == order_id))).scalar_one_or_none()
        if not order:
            await cb.answer("Заказ не найден", show_alert=True)
            return
        ent = (
            await db.execute(select(Entitlement).where(Entitlement.order_id == order.id))
        ).scalar_one_or_none()
        product = (await db.execute(select(Product).where(Product.id == order.product_id))).scalar_one_or_none()

    kb = InlineKeyboardBuilder()
    if ent and ent.status == "active":
        kb.button(text="📦 Открыть мои покупки", callback_data="my_purchases")
        kb.button(text="🏠 В меню", callback_data="home")
        kb.adjust(1)
        title = product.title if product else "Покупка"
        text = (
            f"<b>Оплата подтверждена</b> ✅\n\n"
            f"Товар: {title}\n"
            f"Статус: {STATUS_LABELS.get(ent.status, ent.status)}\n\n"
            "Доступ выдан. Откройте «Мои покупки», чтобы получить детали."
        )
    else:
        kb.button(text="🔄 Проверить ещё раз", callback_data=f"check:{order_id}")
        kb.button(text="⬅️ В каталог", callback_data="catalog")
        kb.adjust(1)
        text = (
            f"<b>Статус заказа:</b> {STATUS_LABELS.get(order.status, order.status)}\n\n"
            "Если вы уже оплатили — подождите немного и нажмите «Проверить ещё раз».\n\n"
            "<i>Если бот запущен локально без публичного HTTPS, вебхук ЮKassa может не доходить — эта кнопка проверяет статус напрямую в ЮKassa.</i>"
        )
    await safe_edit(cb, text, reply_markup=kb.as_markup())
    await cb.answer()


@router.callback_query(F.data == "refresh_payments")
async def refresh_payments(cb: CallbackQuery) -> None:
    user = await _ensure_user(cb.from_user)
    updated = await _sync_pending_payments_for_user(user.id)
    kb = InlineKeyboardBuilder()
    kb.button(text="📦 Мои покупки", callback_data="my_purchases")
    kb.button(text="🏠 В меню", callback_data="home")
    kb.adjust(1)
    msg = (
        f"Проверка завершена. Обновлено оплат: <b>{updated}</b>."
        if updated
        else "Проверка завершена. Новых подтверждённых оплат не найдено."
    )
    if cb.message:
        await safe_edit(cb, msg, reply_markup=kb.as_markup())
    await cb.answer()


def _entitlement_line(ent: Entitlement, product: Product) -> str:
    status = STATUS_LABELS.get(ent.status, ent.status)
    lines = [f"• <b>{product.title}</b>", f"  Статус: {status}"]
    if ent.expires_at:
        lines.append(f"  Доступ до: {ent.expires_at.strftime('%d.%m.%Y %H:%M UTC')}")
    if ent.status == "active":
        if ent.access_type == "channel" and ent.invite_link:
            lines.append(f"  Ссылка: {ent.invite_link}")
        elif ent.access_type == "channel":
            lines.append("  Ссылка будет выдана администратором/настроена для канала.")
        elif ent.access_type == "file":
            lines.append("  Материал будет отправлен администратором после подтверждения.")
        elif ent.access_type == "key":
            lines.append("  Ключ/инструкция будет отправлены администратором.")
    return "\n".join(lines)


@router.callback_query(F.data == "my_purchases")
async def my_purchases(cb: CallbackQuery) -> None:
    async with SessionLocal() as db:
        user = (await db.execute(select(User).where(User.telegram_id == cb.from_user.id))).scalar_one_or_none()
    if user:
        await _sync_pending_payments_for_user(user.id)

    async with SessionLocal() as db:
        user = (await db.execute(select(User).where(User.telegram_id == cb.from_user.id))).scalar_one_or_none()
        if not user:
            rows = []
        else:
            rows = (
                await db.execute(
                    select(Entitlement, Product)
                    .join(Product, Product.id == Entitlement.product_id)
                    .where(Entitlement.user_id == user.id)
                    .order_by(Entitlement.created_at.desc())
                    .limit(20)
                )
            ).all()

    kb = InlineKeyboardBuilder()
    if not rows:
        kb.button(text="🛍 Перейти в каталог", callback_data="catalog")
        kb.button(text="🏠 В меню", callback_data="home")
        kb.adjust(1)
        if cb.message:
            await cb.message.edit_text(
                "<b>Мои покупки</b>\n\nПокупок пока нет. Откройте каталог, чтобы выбрать первый продукт.",
                reply_markup=kb.as_markup(),
            )
        await cb.answer()
        return

    lines = ["<b>Мои покупки</b>\n"]
    for ent, product in rows:
        lines.append(_entitlement_line(ent, product))
        lines.append("")
    kb.button(text="🔄 Проверить оплату", callback_data="refresh_payments")
    kb.button(text="🏠 В меню", callback_data="home")
    kb.adjust(1)
    await safe_edit(cb, "\n".join(lines).strip(), reply_markup=kb.as_markup())
    await cb.answer()

