from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import func, select

from app.bot.handlers.start import is_admin
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.models import Entitlement, Order, Payment, Product, User

router = Router()


def _money(amount_minor: int) -> str:
    return f"{amount_minor / 100:,.0f} ₽".replace(",", " ")


@router.callback_query(F.data == "admin")
async def admin_panel(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id if cb.from_user else None):
        await cb.answer("Нет доступа", show_alert=True)
        return

    async with SessionLocal() as db:
        users = (await db.execute(select(func.count()).select_from(User))).scalar() or 0
        products = (await db.execute(select(func.count()).select_from(Product).where(Product.deleted_at.is_(None)))).scalar() or 0
        active_products = (await db.execute(select(func.count()).select_from(Product).where(Product.is_active.is_(True), Product.deleted_at.is_(None)))).scalar() or 0
        orders = (await db.execute(select(func.count()).select_from(Order))).scalar() or 0
        paid_orders = (await db.execute(select(func.count()).select_from(Order).where(Order.status.in_(["paid", "fulfilled"])) )).scalar() or 0
        pending = (await db.execute(select(func.count()).select_from(Order).where(Order.status == "pending"))).scalar() or 0
        revenue = (await db.execute(select(func.coalesce(func.sum(Order.amount_minor), 0)).where(Order.status.in_(["paid", "fulfilled"])))).scalar() or 0
        active_ents = (await db.execute(select(func.count()).select_from(Entitlement).where(Entitlement.status == "active"))).scalar() or 0

    kb = InlineKeyboardBuilder()
    kb.button(text="📋 Последние заказы", callback_data="admin:orders")
    kb.button(text="👥 Пользователи", callback_data="admin:users")
    kb.button(text="🛍 Товары", callback_data="admin:products")
    kb.button(text="🏠 В меню", callback_data="home")
    kb.adjust(1)

    text = (
        "<b>Админ-панель</b>\n\n"
        f"👥 Пользователи: <b>{users}</b>\n"
        f"🛍 Товары: <b>{active_products}</b> активных / {products} всего\n"
        f"🧾 Заказы: <b>{orders}</b> (оплачено: {paid_orders}, ожидание: {pending})\n"
        f"💰 Выручка: <b>{_money(int(revenue))}</b>\n"
        f"🔑 Активных доступов: <b>{active_ents}</b>\n\n"
        f"<i>YooKassa: {'настроена' if settings.yookassa_enabled else 'не настроена'}</i>"
    )
    if cb.message:
        try:
            await cb.message.edit_text(text, reply_markup=kb.as_markup())
        except Exception:
            await cb.message.answer(text, reply_markup=kb.as_markup())
    await cb.answer()


@router.callback_query(F.data == "admin:orders")
async def admin_orders(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id if cb.from_user else None):
        await cb.answer("Нет доступа", show_alert=True)
        return
    async with SessionLocal() as db:
        rows = (
            await db.execute(
                select(Order, Product, User)
                .join(Product, Product.id == Order.product_id)
                .join(User, User.id == Order.user_id)
                .order_by(Order.created_at.desc())
                .limit(10)
            )
        ).all()
    lines = ["<b>Последние заказы</b>\n"]
    if not rows:
        lines.append("Заказов пока нет.")
    for o, p, u in rows:
        uname = f"@{u.username}" if u.username else (u.first_name or str(u.telegram_id) or str(u.id)[:8])
        lines.append(
            f"• <code>{str(o.id)[:8]}</code> | {o.status} | {_money(o.amount_minor)}\n"
            f"  {p.title} — {uname}"
        )
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ В админку", callback_data="admin")
    kb.adjust(1)
    if cb.message:
        await cb.message.edit_text("\n".join(lines), reply_markup=kb.as_markup())
    await cb.answer()


@router.callback_query(F.data == "admin:users")
async def admin_users(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id if cb.from_user else None):
        await cb.answer("Нет доступа", show_alert=True)
        return
    async with SessionLocal() as db:
        rows = (await db.execute(select(User).order_by(User.created_at.desc()).limit(15))).scalars().all()
    lines = ["<b>Последние пользователи</b>\n"]
    for u in rows:
        uname = f"@{u.username}" if u.username else "—"
        name = (u.first_name or "").strip() or "Без имени"
        lines.append(f"• {name} ({uname}) id={u.telegram_id} роль={u.role}")
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ В админку", callback_data="admin")
    kb.adjust(1)
    if cb.message:
        await cb.message.edit_text("\n".join(lines) if rows else "Пользователей пока нет.", reply_markup=kb.as_markup())
    await cb.answer()


@router.callback_query(F.data == "admin:products")
async def admin_products(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id if cb.from_user else None):
        await cb.answer("Нет доступа", show_alert=True)
        return
    async with SessionLocal() as db:
        rows = (await db.execute(select(Product).where(Product.deleted_at.is_(None)).order_by(Product.sort_order.asc(), Product.created_at.desc()))).scalars().all()
    lines = ["<b>Товары</b>\n"]
    for p in rows:
        mark = "✅" if p.is_active else "⛔"
        lines.append(f"{mark} <b>{p.title}</b>\n  {_money(p.price_minor)} | {p.kind} | {p.access_type} | slug={p.slug}")
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ В админку", callback_data="admin")
    kb.adjust(1)
    if cb.message:
        await cb.message.edit_text("\n".join(lines) if rows else "Товаров нет.", reply_markup=kb.as_markup())
    await cb.answer()
