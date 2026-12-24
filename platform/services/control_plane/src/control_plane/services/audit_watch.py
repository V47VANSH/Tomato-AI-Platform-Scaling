"""Writes the newest hash of every chain of the audit log into the service log, each hour (docs/decisions/0026).

A chain shows by itself that an entry was changed. It cannot show that its newest entries were removed, or that it was
written anew from the start. For that, its newest hash has to be known somewhere outside the database.
"""

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncEngine

from control_plane.repositories import audit_log
from control_plane.repositories.audit_log import Newest

logger = logging.getLogger(__name__)

LOOK_EVERY_SECONDS = 3600


class AuditWatch:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine  # one that can read the log of all teams
        self._known: list[Newest] = []

    async def run(self) -> None:
        """Look again and again until the task is cancelled."""
        while True:
            await self.look()
            await asyncio.sleep(LOOK_EVERY_SECONDS)

    async def look(self) -> None:
        """What we saw the last time must still be there. Then write down what is new. A failure never ends the loop."""
        try:
            async with self._engine.begin() as connection:
                lost = await audit_log.find_lost(connection, self._known)
                newest = await audit_log.read_newest(connection)
        except Exception as error:  # the database, for whatever reason. In an hour we look again
            logger.warning("the audit log could not be read", extra={"reason": repr(error)})
            return
        for entry in lost:
            logger.error("an entry of the audit log was removed or changed", extra={"entry": entry})
        for one in newest:
            if one not in self._known:
                fields = {"team": str(one.team_id or "platform"), "entry": one.id, "row_hash": one.row_hash}
                logger.info("the newest entry of an audit log", extra=fields)
        self._known = newest
