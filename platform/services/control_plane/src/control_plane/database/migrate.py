"""Move the tables forwards to the newest version, or back again."""

from dataclasses import dataclass
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import URL

from control_plane.database.sql_files import MIGRATIONS, TELEMETRY_VERSIONS, VERSIONS


@dataclass(frozen=True)
class History:
    """All migrations of one database, in their order."""

    versions: Path
    schema: str  # where Alembic notes which of them have run


MAIN = History(VERSIONS, "control")
TELEMETRY = History(TELEMETRY_VERSIONS, "telemetry")


def migrate_forwards(address: URL, history: History = MAIN) -> None:
    command.upgrade(create_config(address, history), "head")


def migrate_back_to_nothing(address: URL, history: History = MAIN) -> None:
    """Remove every table and all their data. For tests, which prove that each migration can be taken back."""
    command.downgrade(create_config(address, history), "base")


def create_config(address: URL, history: History = MAIN) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.set_main_option("path_separator", "newline")  # our folder names may contain spaces
    config.set_main_option("version_locations", str(history.versions))
    # Passed as an attribute and not as an option, because Alembic prints its options in some errors.
    config.attributes["address"] = address
    config.attributes["schema"] = history.schema
    return config
