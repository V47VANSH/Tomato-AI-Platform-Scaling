"""The running service's connections to the main database."""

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

    async def close(self) -> None:
        for engine in (self.team, self.platform, self.snapshot):
            await engine.dispose()


def connect(settings: Settings) -> Database:
    return Database(
        team=create_engine(settings, "control_app", settings.control_app_password),
        platform=create_engine(settings, "control_platform", settings.control_platform_password),
        snapshot=create_engine(settings, "control_snapshot", settings.control_snapshot_password),
    )


def create_engine(settings: Settings, user: str, password: SecretStr) -> AsyncEngine:
    address = URL.create(
        "postgresql+asyncpg",
        username=user,
        password=password.get_secret_value(),
        host=settings.database_host,
        port=settings.database_port,
        database=settings.database_name,
    )
    return create_async_engine(
        address,
        pool_pre_ping=True,  # after a restart of the database, replace dead connections instead of failing once each
        hide_parameters=True,  # an error would otherwise print the values of the query, such as an email address
    )


async def is_database_ready(database: Database) -> bool:
    """Can each of our users reach the database, log in, and find its tables? With no team set this reads no row."""
    try:
        async with asyncio.timeout(READY_TIMEOUT_SECONDS):
            for engine in (database.team, database.platform, database.snapshot):
                async with engine.connect() as connection:
                    await connection.execute(text("SELECT FROM control.teams LIMIT 1"))
    except Exception as error:  # whatever the reason, the answer is no
        logger.warning("the database is not ready", extra={"reason": repr(error)})
        return False
    return True
