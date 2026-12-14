from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select, update

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.kafka import publish_event, stop_producer
from app.core.logging import configure_logging, logger
from app.core.models import OutboxEvent


async def publish_outbox_once() -> int:
    async with SessionLocal() as db:
        rows = (
            await db.execute(
                select(OutboxEvent)
                .where(OutboxEvent.published_at.is_(None))
                .order_by(OutboxEvent.occurred_at)
                .limit(100)
            )
        ).scalars().all()
        if not rows:
            return 0

        published_ids = []
        for row in rows:
            try:
                await publish_event(
                    settings.kafka_topic,
                    key=str(row.aggregate_id),
                    value=row.payload,
                )
                published_ids.append(row.id)
            except Exception as e:
                await db.execute(
                    update(OutboxEvent)
                    .where(OutboxEvent.id == row.id)
                    .values(attempts=OutboxEvent.attempts + 1, last_error=str(e)[:1000])
                )
                logger.warning("outbox.publish_failed", event_id=str(row.id), error=str(e))

        if published_ids:
            await db.execute(
                update(OutboxEvent)
                .where(OutboxEvent.id.in_(published_ids))
                .values(published_at=datetime.now(UTC), last_error=None)
            )
        await db.commit()
        if published_ids:
            logger.info("outbox.published", count=len(published_ids))
        return len(published_ids)


async def main() -> None:
    configure_logging()
    logger.info("worker.start")
    while True:
        try:
            await publish_outbox_once()
        except Exception:
            logger.exception("worker.loop.error")
        await asyncio.sleep(2)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        try:
            asyncio.run(stop_producer())
        except Exception:
            pass
