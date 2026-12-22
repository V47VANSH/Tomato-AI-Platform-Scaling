"""The running service's connections to the main database."""

import asyncio
import logging

from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from control_plane.settings import Settings

logger = logging.getLogger(__name__)

# Whoever asks whether we are ready asks again in a few seconds. An answer that comes later is of no use.
READY_TIMEOUT_SECONDS = 2


def create_team_engine(settings: Settings) -> AsyncEngine:
    """Create the connections for a team's own pages. They are opened when first needed, and then used again.

    They belong to the user control_app, which the row rules limit to one team at a time.
    """
    address = URL.create(
        "postgresql+asyncpg",
        username="control_app",
        password=settings.control_app_password.get_secret_value(),
        host=settings.database_host,
        port=settings.database_port,
        database=settings.database_name,
    )
    return create_async_engine(
        address,
        pool_pre_ping=True,  # after a restart of the database, replace dead connections instead of failing once each
        hide_parameters=True,  # an error would otherwise print the values of the query, such as an email address
    )


async def is_database_ready(engine: AsyncEngine) -> bool:
    """Can we reach the database, log in, and find our tables? With no team set this reads no row."""
    try:
        async with asyncio.timeout(READY_TIMEOUT_SECONDS), engine.connect() as connection:
            await connection.execute(text("SELECT FROM control.teams LIMIT 1"))
    except Exception as error:  # whatever the reason, the answer is no
        logger.warning("the database is not ready", extra={"reason": repr(error)})
        return False
    return True
