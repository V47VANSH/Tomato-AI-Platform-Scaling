"""Bring the main database up to date:  python -m control_plane.database

Run it before every release, and as often as you like: it does only what is missing. It reads the administrator's
address from DATABASE_URL, and the password of each database user from <USER>_DB_PASSWORD. No running service needs
either the administrator or the migrator.
"""

import logging
import os
import sys

import psycopg
from sqlalchemy import make_url
from tomato_common.logs import configure_logs
from tomato_common.redaction import Redactor, find_secrets

from control_plane.database.migrate import migrate_forwards
from control_plane.database.users import MIGRATOR, password_variable, prepare_server

logger = logging.getLogger("control_plane.database")


def main() -> int:
    configure_logs("database-migration", "INFO", Redactor(find_secrets(os.environ)))

    for name in ("DATABASE_URL", password_variable(MIGRATOR)):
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
