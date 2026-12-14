from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.models import User


async def main(telegram_id: int) -> None:
    async with SessionLocal() as db:
        user = (await db.execute(select(User).where(User.telegram_id == telegram_id))).scalar_one_or_none()
        if not user:
            print("User not found. Ask the user to /start the bot first.")
            return
        user.role = "owner"
        await db.commit()
        print(f"User {telegram_id} is now owner")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/create_admin.py <telegram_id>")
        raise SystemExit(2)
    asyncio.run(main(int(sys.argv[1])))
