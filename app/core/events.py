from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import OutboxEvent


def new_event_id() -> uuid.UUID:
    # UUID4 is enough for v1; schema/doc mention v7 preference but DB stores UUID.
    return uuid.uuid4()


def envelope(
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: uuid.UUID,
    payload: dict[str, Any],
    correlation_id: str | None = None,
    causation_id: str | None = None,
    producer: str = "web",
    event_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    eid = event_id or new_event_id()
    return {
        "event_id": str(eid),
        "event_type": event_type,
        "event_version": 1,
        "occurred_at": datetime.now(UTC).isoformat(),
        "producer": producer,
        "aggregate_type": aggregate_type,
        "aggregate_id": str(aggregate_id),
        "correlation_id": correlation_id,
        "causation_id": causation_id,
        "payload": payload,
    }


async def emit(
    db: AsyncSession,
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: uuid.UUID,
    payload: dict[str, Any],
    correlation_id: str | None = None,
    causation_id: str | None = None,
) -> uuid.UUID:
    event_id = new_event_id()
    body = envelope(
        event_type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        payload=payload,
        correlation_id=correlation_id,
        causation_id=causation_id,
        event_id=event_id,
    )
    await db.execute(
        insert(OutboxEvent).values(
            id=event_id,
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            event_type=event_type,
            payload=body,
        )
    )
    return event_id
