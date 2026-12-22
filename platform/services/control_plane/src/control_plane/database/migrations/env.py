"""Alembic runs this file for every migration command. It connects, and runs all of them in one transaction."""

from alembic import context
from sqlalchemy import create_engine, text

# Alembic's own table notes which migrations have run. It lives beside the tables it speaks about.
VERSION_TABLE_SCHEMA = "control"

engine = create_engine(context.config.attributes["address"])
try:
    with engine.connect() as connection:
        context.configure(connection=connection, version_table_schema=VERSION_TABLE_SCHEMA)
        with context.begin_transaction():
            # A change that waits for a busy table makes everyone else wait behind it. Better to give up and try later.
            connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            context.run_migrations()
finally:
    engine.dispose()
