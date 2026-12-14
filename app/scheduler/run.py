from __future__ import annotations

import asyncio

from app.core.logging import configure_logging, logger


async def main() -> None:
    configure_logging()
    logger.info("scheduler.start")
    # M3+: renewals, dunning, expirations, reconciliation.
    while True:
        logger.info("scheduler.tick")
        await asyncio.sleep(60)


if __name__ == "__main__":
    asyncio.run(main())
