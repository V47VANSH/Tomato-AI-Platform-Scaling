"""The data of the load tests (tests/load/database). Those take half an hour. Here we see earlier if it still fits."""

import asyncio
import json
from typing import Any

from control_plane.database import migrate, users
from control_plane.database.connection import connect
from control_plane.database.migrate import migrate_forwards
from control_plane.repositories.snapshot import read_snapshot

from .models import create_models
from .throwaway_server import REPOSITORY, Database, create_database, make_settings

FOLDER = REPOSITORY / "tests/load/database"


def read_settings(database: Database) -> dict[str, Any]:
    async def read() -> dict[str, Any]:
        connections = connect(make_settings(database))
        try:
            async with connections.snapshot.begin() as connection:
                return await read_snapshot(connection)
        finally:
            await connections.close()

    return asyncio.run(read())


def test_the_data_of_the_load_tests_fits_the_databases(server_port: int) -> None:
    database = create_database(server_port, "load")
    migrate_forwards(database.migrator_address())
    create_models(database)
    with database.connect("postgres") as owner:
        owner.execute((FOLDER / "seed.sql").read_bytes())

    settings = read_settings(database)
    keys = settings["keys"]
    assert len(keys) == 10_001  # one of them is for tools
    lists = {row["id"]: json.dumps(row["things"], default=str) for row in settings["access"]}
    assert len({lists[key["access"]] for key in keys}) == 400  # no team can share its list with another one


def test_the_data_for_the_traces_fits_too(server_port: int) -> None:
    telemetry = create_database(server_port, "load_telemetry", users.TELEMETRY)
    migrate_forwards(telemetry.migrator_address(), migrate.TELEMETRY)
    with telemetry.connect("postgres") as owner:
        owner.execute((FOLDER / "seed_telemetry.sql").read_bytes())
        assert owner.execute("SELECT count(*) FROM telemetry.traces").fetchone() == (200_000,)
