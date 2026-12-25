"""What is kept of the questions and answers of a team, for how long, and who may read it."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncEngine

from control_plane.domain.permissions import Permission
from control_plane.domain.problems import NotFound
from control_plane.repositories import kept as rows
from control_plane.repositories.kept import ApplicationTexts, Readers
from control_plane.services.visit import Visit

logger = logging.getLogger(__name__)

STRICTNESS: dict[Readers, int] = {"role": 0, "owner": 1, "nobody": 2}
FORGET_EVERY_SECONDS = 3600


class Kept(BaseModel):
    text_days: int  # 0: no text at all
    applications: list[ApplicationTexts]


async def show(visit: Visit) -> Kept:
    return Kept(
        text_days=await rows.read_days(visit.connection, visit.team_id),
        applications=await rows.list_applications(visit.connection, visit.team_id),
    )


async def set_days(visit: Visit, days: int) -> None:
    before = await rows.read_days(visit.connection, visit.team_id, is_for_a_change=True)
    if days == before:
        return
    await rows.set_days(visit.connection, visit.team_id, days)
    await visit.record(
        "team.text_days_changed", "teams", visit.team_id, before={"text_days": before}, after={"text_days": days}
    )


async def set_application(visit: Visit, application_id: UUID, *, keeps_texts: bool, text_readers: Readers) -> None:
    """Whoever makes applications may be stricter. To keep more, or to let more people read, is a matter of access."""
    old = await rows.lock_application(visit.connection, visit.team_id, application_id)
    if old is None:
        raise NotFound("There is no such application in this team.")
    if (keeps_texts and not old.keeps_texts) or STRICTNESS[text_readers] < STRICTNESS[old.text_readers]:
        visit.access.check(Permission.ACCESS_MANAGE)
    before = {"name": old.name, "keeps_texts": old.keeps_texts, "text_readers": old.text_readers}
    after = {"name": old.name, "keeps_texts": keeps_texts, "text_readers": text_readers}
    if after == before:
        return
    await rows.set_application(
        visit.connection, visit.team_id, application_id, keeps_texts=keeps_texts, text_readers=text_readers
    )
    await visit.record("application.texts_changed", "applications", application_id, before=before, after=after)


async def find_oldest_text(visit: Visit) -> datetime:
    """A team that has just chosen fewer days reads nothing older at once, and not only when it is deleted."""
    return datetime.now(UTC) - timedelta(days=await rows.read_days(visit.connection, visit.team_id))


async def find_closed_applications(visit: Visit) -> list[str]:
    """The names of those whose texts this person may not read, although their role allows it for others."""
    applications = await rows.list_applications(visit.connection, visit.team_id)
    return [one.name for one in applications if not may_read_texts(visit, one)]


async def may_read_texts_of(visit: Visit, application_id: UUID) -> bool:
    """An agent is an application with the same id. One of another team is not in the list: its own team decides."""
    applications = await rows.list_applications(visit.connection, visit.team_id)
    return all(may_read_texts(visit, one) for one in applications if one.id == application_id)


def may_read_texts(visit: Visit, application: ApplicationTexts) -> bool:
    if application.text_readers == "owner":
        return application.owner_id == visit.person.id
    return application.text_readers == "role"


class Forgetting:
    """Deletes the texts of teams that keep them for less than the usual time."""

    def __init__(self, settings: AsyncEngine, traces: AsyncEngine) -> None:
        self._settings = settings
        self._traces = traces

    async def run(self) -> None:
        """Look again and again until the task is cancelled."""
        while True:
            await self.forget()
            await asyncio.sleep(FORGET_EVERY_SECONDS)

    async def forget(self) -> None:
        """A failure never ends the loop. In an hour we try again."""
        try:
            async with self._settings.connect() as connection:
                teams = await rows.list_teams_with_fewer_days(connection)
            for team_id, days in teams:
                async with self._traces.begin() as traces:
                    gone = await rows.forget_texts(traces, team_id, days)
                if gone:
                    logger.info("texts deleted, as their team wants", extra={"team": str(team_id), "texts": gone})
        except Exception as error:  # the databases, for whatever reason
            logger.warning("old texts could not be deleted", extra={"reason": repr(error)})
