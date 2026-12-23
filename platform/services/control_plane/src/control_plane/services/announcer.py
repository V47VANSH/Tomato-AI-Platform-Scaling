"""Tells the gateways within a second that settings have changed.

Nobody who changes a setting has to think of it: this looks at the one version that the database keeps. If it stops or
Redis is down, gateways still notice every change, because they ask by themselves every ten seconds.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Protocol
from uuid import UUID

from control_plane.services.gateway_settings import GatewaySettings, Snapshot

logger = logging.getLogger(__name__)

LOOK_EVERY_SECONDS = 0.5

# Redis may have lost its copy, for example after a restart. A gateway would need it exactly when we are down.
REPEAT_AFTER_SECONDS = 60


class Publisher(Protocol):
    async def publish(self, snapshot: Snapshot) -> None: ...


class Announcer:
    def __init__(
        self, settings: GatewaySettings, publisher: Publisher, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._settings = settings
        self._publisher = publisher
        self._clock = clock
        self._announced: UUID | None = None
        self._announced_at = 0.0
        self._is_failing = False

    async def run(self) -> None:
        """Look again and again until the task is cancelled."""
        while True:
            await self.look()
            await asyncio.sleep(LOOK_EVERY_SECONDS)

    async def look(self) -> None:
        """Look once. A failure is logged once and not twice a second, and never ends the loop."""
        try:
            await self._announce_if_needed()
        except Exception as error:  # the database or Redis, for whatever reason. The next look tries again
            if not self._is_failing:
                logger.warning("changes of the settings cannot be announced", extra={"reason": repr(error)})
            self._is_failing = True
            return
        if self._is_failing:
            logger.info("changes of the settings are announced again")
        self._is_failing = False

    async def _announce_if_needed(self) -> None:
        now = self._clock()
        is_old = now - self._announced_at >= REPEAT_AFTER_SECONDS
        if await self._settings.read_version() == self._announced and not is_old:
            return
        newest = await self._settings.get_newest()
        await self._publisher.publish(newest)
        self._announced, self._announced_at = newest.version, now
