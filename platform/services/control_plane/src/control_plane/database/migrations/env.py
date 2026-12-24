"""Alembic runs this file for every migration command. It connects, and runs all of them in one transaction."""

from alembic import context
from sqlalchemy import create_engine, text

engine = create_engine(context.config.attributes["address"])
try:
    with engine.connect() as connection:
        # Alembic's own table notes which migrations have run. It lives beside the tables it speaks about.
        context.configure(connection=connection, version_table_schema=context.config.attributes["schema"])
        with context.begin_transaction():
            # A change that waits for a busy table makes everyone else wait behind it. Better to give up and try later.
            connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            context.run_migrations()
finally:
    engine.dispose()
