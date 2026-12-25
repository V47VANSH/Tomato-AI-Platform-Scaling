"""Takes one run after the other, starts what is in the timetables, and tidies up."""

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncEngine
from tomato_common.conversations import Conversations
from tomato_common.redaction import Redactor

from agent_runtime.agents import storage
from agent_runtime.agents.engine import Engine, make_title
from agent_runtime.agents.storage import Run
from agent_runtime.customers import storage as customers

logger = logging.getLogger(__name__)

REST_SECONDS = 1.0  # between two looks at an empty queue
LONGER_REST_SECONDS = 5.0  # after a failure of something else, such as the database
ALIVE_EVERY_SECONDS = 1  # so soon a stopped run ends. One that says nothing for two minutes counts as lost
TIDY_EVERY_SECONDS = 20
MOST_OF_A_TEAM = 4  # runs at the same moment


class Worker:
    def __init__(self, database: AsyncEngine, engine: Engine) -> None:
        self._database = database
        self._engine = engine

    async def run(self) -> None:
        """Until it is cancelled."""
        while True:
            try:
                rest = 0.0 if await self.take_one() else REST_SECONDS
            except Exception:
                logger.exception("a run of an agent has ended badly")
                rest = LONGER_REST_SECONDS
            await asyncio.sleep(rest)

    async def take_one(self) -> bool:
        """False: nothing waits."""
        async with self._database.begin() as connection:
            run = await storage.take_run(connection, MOST_OF_A_TEAM)
        if run is None:
            return False
        work = asyncio.create_task(self._engine.work_on(run))
        watching = asyncio.create_task(self._watch(run, work))
        try:
            await work
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():  # type: ignore[union-attr]  # we are told to stop, not only the run
                work.cancel()
                await asyncio.gather(work, return_exceptions=True)
                raise
        finally:
            watching.cancel()
        logger.info("a run of an agent has come to a stop", extra={"run_id": str(run.id), "team_id": str(run.team_id)})
        return True

    async def _watch(self, run: Run, work: asyncio.Task[None]) -> None:
        """Say that it is still alive, and end it if somebody has stopped it."""
        while True:
            await asyncio.sleep(ALIVE_EVERY_SECONDS)
            try:
                async with self._database.begin() as connection:
                    goes_on = await storage.stay_alive(connection, run.id)
            except Exception:  # noqa: BLE001  the next second is good enough
                logger.warning("a run could not say that it is alive", extra={"run_id": str(run.id)})
                continue
            if not goes_on:
                work.cancel()
                return


class Timetable:
    def __init__(self, database: AsyncEngine, conversations: Conversations) -> None:
        self._database = database
        self._conversations = conversations

    async def run(self) -> None:
        """Until it is cancelled."""
        while True:
            try:
                while await self.start_one():
                    pass
                async with self._database.begin() as connection:
                    await storage.tidy_up(connection)
                    await storage.forget_old(connection)
                    await customers.forget_old(connection)
            except Exception:
                logger.exception("the timetables could not be read")
            await asyncio.sleep(TIDY_EVERY_SECONDS)

    async def start_one(self) -> bool:
        """False: nothing is due."""
        async with self._database.begin() as connection:
            task = await storage.take_due(connection)
            if task is None:
                return False
            if task.is_on:
                session_id = await storage.add_session(
                    connection, task.agent_id, task.team_id, task.team_id, None, "timetable", make_title(task.name)
                )
                sealed = self._conversations.seal(task.question, str(session_id))
                shown = Redactor().clean_text(task.question)
                await storage.add_run(connection, session_id, task.agent_id, "timetable", sealed, shown)
        return True
