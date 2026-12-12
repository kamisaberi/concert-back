"""Periodically release expired 10-minute seat reservations."""
from __future__ import annotations

import asyncio
import logging

from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.services.booking_service import expire_stale_reservations

logger = logging.getLogger("aryotik.tasks")


async def release_expired_loop() -> None:
    interval = max(settings.release_task_interval_seconds, 5)
    while True:
        await asyncio.sleep(interval)
        try:
            async with AsyncSessionLocal() as session:
                released = await expire_stale_reservations(session)
                if released:
                    logger.info("Released %s expired reservation(s).", released)
        except asyncio.CancelledError:  # pragma: no cover
            raise
        except Exception:  # pragma: no cover - keep the loop alive
            logger.exception("Failed to release expired reservations.")
