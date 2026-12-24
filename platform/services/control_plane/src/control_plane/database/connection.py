"""The running service's connections to its two databases."""

import asyncio
import logging
from dataclasses import dataclass

from pydantic import SecretStr
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from control_plane.settings import Settings

logger = logging.getLogger(__name__)

# Whoever asks whether we are ready asks again in a few seconds. An answer that comes later is of no use.
READY_TIMEOUT_SECONDS = 2


@dataclass(frozen=True)
class Database:
    """One set of connections for each database user, because each may do something else.

    A piece of work takes the one with the fewest rights. Connections are opened when first needed, and then used again.
    """

    team: AsyncEngine  # control_app: the pages of one team. The row rules limit it to one team at a time
    platform: AsyncEngine  # control_platform: all teams. Only after a check that the caller may do this
    snapshot: AsyncEngine  # control_snapshot: reads all settings, changes nothing
    # The same two users again, in the other database: the one with the traces.
    team_traces: AsyncEngine
    all_traces: AsyncEngine  # has no right to the text of any question or answer

    async def close(self) -> None:
        for engine in (self.team, self.platform, self.snapshot, self.team_traces, self.all_traces):
            await engine.dispose()


def connect(settings: Settings) -> Database:
    main = (settings.database_host, settings.database_port, settings.database_name)
    telemetry = (
        settings.telemetry_database_host,
        settings.telemetry_database_port,
        settings.telemetry_database_name,
    )
    return Database(
        team=create_engine(main, "control_app", settings.control_app_password),
        platform=create_engine(main, "control_platform", settings.control_platform_password),
        snapshot=create_engine(main, "control_snapshot", settings.control_snapshot_password),
        team_traces=create_engine(telemetry, "control_app", settings.control_app_password),
        all_traces=create_engine(telemetry, "control_platform", settings.control_platform_password),
    )


def create_engine(place: tuple[str, int, str], user: str, password: SecretStr) -> AsyncEngine:
    host, port, name = place
    address = URL.create(
        "postgresql+asyncpg", username=user, password=password.get_secret_value(), host=host, port=port, database=name
    )
    return create_async_engine(
        address,
        pool_pre_ping=True,  # after a restart of the database, replace dead connections instead of failing once each
        hide_parameters=True,  # an error would otherwise print the values of the query, such as an email address
    )


async def is_database_ready(database: Database) -> bool:
    """Can each of our users reach the main database, log in, and find its tables? With no team set this reads no row.

    The other database does not count: without it only reports are missing, and keys and budgets work.
    """
    try:
        async with asyncio.timeout(READY_TIMEOUT_SECONDS):
            for engine in (database.team, database.platform, database.snapshot):
                async with engine.connect() as connection:
                    await connection.execute(text("SELECT FROM control.teams LIMIT 1"))
    except Exception as error:  # whatever the reason, the answer is no
        logger.warning("the database is not ready", extra={"reason": repr(error)})
        return False
    return True
