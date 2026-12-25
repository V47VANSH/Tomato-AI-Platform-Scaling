"""What the tests in this folder share."""

from collections.abc import Iterator

import pytest
from control_plane.database import migrate, users
from control_plane.database.migrate import migrate_forwards

from .console import ConsoleForTests, run_console
from .models import create_models
from .teams import Team, create_team
from .throwaway_server import Database, create_database, make_settings, run_redis, run_server


@pytest.fixture(scope="session")
def server_port() -> Iterator[int]:
    with run_server() as port:
        yield port


@pytest.fixture(scope="session")
def redis_port() -> Iterator[int]:
    with run_redis() as port:
        yield port


@pytest.fixture(scope="session")
def database(server_port: int) -> Database:
    """The database most tests share. Each test makes its own teams in it, so they do not disturb each other."""
    database = create_database(server_port, "tomato")
    migrate_forwards(database.migrator_address())
    return database


@pytest.fixture(scope="session")
def telemetry(server_port: int) -> Database:
    """The database with the traces."""
    database = create_database(server_port, "tomato_telemetry", users.TELEMETRY)
    migrate_forwards(database.migrator_address(), migrate.TELEMETRY)
    return database


@pytest.fixture
def team_a(database: Database) -> Team:
    return create_team(database)


@pytest.fixture
def team_b(database: Database) -> Team:
    return create_team(database)


@pytest.fixture(scope="session")
def models(database: Database) -> dict[str, str]:
    return create_models(database)


@pytest.fixture(scope="session")
def console(database: Database, telemetry: Database) -> Iterator[ConsoleForTests]:
    """The console's API. All tests share it, as they share the database."""
    with run_console(database, make_settings(database)) as console:
        yield console
