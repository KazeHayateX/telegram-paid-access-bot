from __future__ import annotations

from aiogram.types import CallbackQuery


async def safe_edit(cb: CallbackQuery, text: str, *, reply_markup=None) -> None:
    """Edit message text; if message is a photo (no text) or edit fails, send a new message."""
    msg = cb.message
    if not msg:
        return
    try:
        await msg.edit_text(text, reply_markup=reply_markup)
        return
    except Exception:
        pass
    try:
        await msg.delete()
    except Exception:
        pass
    await msg.answer(text, reply_markup=reply_markup)
