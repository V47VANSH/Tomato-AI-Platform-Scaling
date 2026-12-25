"""The connections of the agent runtime. Its database user can read files and search, and cannot approve anything."""

from sqlalchemy import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from agent_runtime.settings import Settings


def connect(settings: Settings) -> AsyncEngine:
    address = URL.create(
        "postgresql+asyncpg",
        username="agent_runtime",
        password=settings.database_password.get_secret_value(),
        host=settings.database_host,
        port=settings.database_port,
        database=settings.database_name,
    )
    # An error would otherwise print the values of a query, such as what somebody has asked.
    return create_async_engine(address, pool_pre_ping=True, hide_parameters=True)
