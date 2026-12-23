"""Bring the main database up to date:  python -m control_plane.database

Run it before every release, and as often as you like: it does only what is missing. It reads the administrator's
address from DATABASE_URL, and the password of each database user from <USER>_DB_PASSWORD. No running service needs
either the administrator or the migrator.

It has three steps: the database users, the tables, and the first providers, models and routes. If MOCK_PROVIDER_URL is
set, the pretend providers for tests are added too.
"""

import asyncio
import logging
import os
import sys

import psycopg
from sqlalchemy import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine
from tomato_common.logs import configure_logs
from tomato_common.redaction import Redactor, find_secrets

from control_plane.database.migrate import migrate_forwards
from control_plane.database.users import MIGRATOR, password_variable, prepare_server
from control_plane.services.catalog import add_missing, read_real_catalog, read_test_catalog

logger = logging.getLogger("control_plane.database")

PLATFORM = "control_platform"


def main() -> int:
    configure_logs("database-migration", "INFO", Redactor(find_secrets(os.environ)))

    for name in ("DATABASE_URL", password_variable(MIGRATOR), password_variable(PLATFORM)):
        if not os.environ.get(name):
            logger.error("%s is not set. Copy it from .env.example to .env", name)
            return 1

    administrator_address = os.environ["DATABASE_URL"]
    try:
        with psycopg.connect(administrator_address, connect_timeout=10) as administrator:
            prepare_server(administrator, os.environ)
    except psycopg.OperationalError as error:
        logger.error("cannot use the database: %s", error)  # noqa: TRY400  the reason is enough, without a traceback
        return 1
    logger.info("the database users are ready")

    migrator_address = make_url(administrator_address).set(
        drivername="postgresql+psycopg",
        username=MIGRATOR,
        password=os.environ[password_variable(MIGRATOR)],
    )
    migrate_forwards(migrator_address)
    logger.info("the tables are up to date")

    platform_address = migrator_address.set(
        drivername="postgresql+asyncpg", username=PLATFORM, password=os.environ[password_variable(PLATFORM)]
    )
    added = asyncio.run(fill_catalog(platform_address, os.environ.get("MOCK_PROVIDER_URL", "")))
    logger.info("the catalog is complete", extra={"added": added})
    return 0


async def fill_catalog(address: URL, mock_provider_url: str) -> list[str]:
    """Add the first providers, models and routes in one transaction. Return the names of the new ones."""
    engine = create_async_engine(address, hide_parameters=True)
    try:
        async with engine.begin() as connection:
            added = await add_missing(connection, read_real_catalog())
            if mock_provider_url:
                added += await add_missing(connection, read_test_catalog(mock_provider_url))
            return added
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
