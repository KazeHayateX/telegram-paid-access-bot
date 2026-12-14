from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.core.config import settings

router = Router()

BANNER_URL = "https://images.unsplash.com/photo-1556742049-0cfed4f6a45d?auto=format&fit=crop&w=1200&h=630&q=80"


def is_admin(user_id: int | None) -> bool:
    return bool(user_id and user_id in settings.admin_ids)


def main_menu_kb(user_id: int | None = None):
    kb = InlineKeyboardBuilder()
    kb.button(text="🛍 Каталог", callback_data="catalog")
    kb.button(text="📦 Мои покупки", callback_data="my_purchases")
    kb.button(text="🔄 Проверить оплату", callback_data="refresh_payments")
    kb.button(text="ℹ️ Как это работает", callback_data="how")
    kb.button(text="💬 Поддержка", callback_data="support")
    if is_admin(user_id):
        kb.button(text="🛠 Админ-панель", callback_data="admin")
    kb.adjust(1)
    return kb.as_markup()


def welcome_text(name: str) -> str:
    brand = settings.app_brand or "GateKey"
    return (
        f"<b>{brand}</b> — платформа платного доступа\n\n"
        f"Привет, {name}! 👋\n"
        "Здесь вы можете купить доступ к закрытым материалам, каналам и цифровым продуктам.\n\n"
        "<b>Что вы получаете:</b>\n"
        "• удобный каталог и быстрый заказ\n"
        "• оплату картой/СБП через YooKassa\n"
        "• автоматическую проверку платежа\n"
        "• выдачу доступа сразу после оплаты\n"
        "• историю покупок в одном месте\n\n"
        "Выберите действие ниже 👇"
    )


async def show_home(message: Message, *, edit: bool = False) -> None:
    name = message.from_user.first_name if message.from_user else "друг"
    text = welcome_text(name)
    markup = main_menu_kb(message.from_user.id if message.from_user else None)
    if edit:
        try:
            await message.edit_text(text, reply_markup=markup)
            return
        except Exception:
            pass
        try:
            await message.answer(text, reply_markup=markup)
            return
        except Exception:
            return
    try:
        await message.answer_photo(photo=BANNER_URL, caption=text, reply_markup=markup)
    except Exception:
        await message.answer(text, reply_markup=markup)


@router.message(CommandStart())
async def start(message: Message) -> None:
    await show_home(message)


@router.callback_query(F.data == "home")
async def home(cb: CallbackQuery) -> None:
    if cb.message:
        await show_home(cb.message, edit=True)
    await cb.answer()


@router.callback_query(F.data == "how")
async def how_it_works(cb: CallbackQuery) -> None:
    kb = InlineKeyboardBuilder()
    kb.button(text="🛍 Перейти в каталог", callback_data="catalog")
    kb.button(text="⬅️ Назад", callback_data="home")
    kb.adjust(1)
    text = (
        "<b>Как это работает</b>\n\n"
        "1. Выбираете продукт в каталоге.\n"
        "2. Нажимаете «Купить» и оплачиваете через YooKassa.\n"
        "3. Возвращаетесь в бот и нажимаете «Проверить оплату».\n"
        "4. После подтверждения доступ появляется в «Мои покупки».\n\n"
        "<i>Совет: если вебхук не настроен (локальный запуск), кнопка «Проверить оплату» сама подтянет статус из YooKassa.</i>"
    )
    if cb.message:
        try:
            await cb.message.edit_text(text, reply_markup=kb.as_markup())
        except Exception:
            await cb.message.answer(text, reply_markup=kb.as_markup())
    await cb.answer()


@router.callback_query(F.data == "support")
async def support(cb: CallbackQuery) -> None:
    kb = InlineKeyboardBuilder()
    contact = settings.support_username or settings.support_url or "администратору"
    if settings.support_url:
        kb.button(text="💬 Написать в поддержку", url=settings.support_url)
    elif settings.support_username and settings.support_username.startswith("@"):
        kb.button(text="💬 Написать в поддержку", url=f"https://t.me/{settings.support_username.lstrip('@')}")
    kb.button(text="⬅️ Назад", callback_data="home")
    kb.adjust(1)
    text = (
        "<b>Поддержка</b>\n\n"
        f"По вопросам оплаты и доступа напишите: {contact}\n\n"
        "Чтобы мы помогли быстрее, укажите:\n"
        "• название товара\n"
        "• время оплаты\n"
        "• номер заказа или скриншот"
    )
    if cb.message:
        try:
            await cb.message.edit_text(text, reply_markup=kb.as_markup())
        except Exception:
            await cb.message.answer(text, reply_markup=kb.as_markup())
    await cb.answer()
