from __future__ import annotations

import asyncio

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.bot.handlers.admin import router as admin_router
from app.bot.handlers.catalog import router as catalog_router
from app.bot.handlers.start import router as start_router
from app.core.config import settings
from app.core.logging import configure_logging, logger


async def main() -> None:
    configure_logging()
    if not settings.telegram_bot_token:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN is not configured. Put it into .env before starting the bot."
        )

    bot = Bot(
        token=settings.telegram_bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(start_router)
    dp.include_router(catalog_router)
    dp.include_router(admin_router)

    logger.info("bot.start")
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
