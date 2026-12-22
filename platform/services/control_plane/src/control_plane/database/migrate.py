"""Move the tables forwards to the newest version, or back again."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import URL

MIGRATIONS = Path(__file__).parent / "migrations"


def migrate_forwards(address: URL) -> None:
    command.upgrade(create_config(address), "head")


def migrate_back_to_nothing(address: URL) -> None:
    """Remove every table and all their data. For tests, which prove that each migration can be taken back."""
    command.downgrade(create_config(address), "base")


def create_config(address: URL) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    # Passed as an attribute and not as an option, because Alembic prints its options in some errors.
    config.attributes["address"] = address
    return config
