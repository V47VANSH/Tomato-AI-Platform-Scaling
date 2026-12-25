"""Removes what nobody should keep for ever."""

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncEngine

from agent_runtime.knowledge import storage

logger = logging.getLogger(__name__)

EVERY_SECONDS = 3600


async def forget_old_searches(database: AsyncEngine) -> None:
    """Once an hour, until it is cancelled."""
    while True:
        try:
            async with database.begin() as connection:
                await storage.forget_old_searches(connection)
        except Exception:  # noqa: BLE001  the next hour is good enough
            logger.warning("old searches could not be removed")
        await asyncio.sleep(EVERY_SECONDS)
