"""A Postgres server only for these tests. It starts empty, lives in memory and disappears at the end.

The tests log in as each real database user, so they need passwords, and a server whose users they may change. That is
why they do not use the databases of compose.yaml.
"""

import re
import subprocess
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
from control_plane.database.users import MIGRATOR, SERVICES, password_variable, prepare_server
from sqlalchemy import URL

REPOSITORY = Path(__file__).resolve().parents[6]
PASSWORD = "only-for-tests"
GATEWAY_TOKEN = "the-gateway-in-tests"


@dataclass
class Database:
    port: int
    name: str

    def connect(self, user: str) -> psycopg.Connection:
        return psycopg.connect(host="127.0.0.1", port=self.port, dbname=self.name, user=user, password=PASSWORD)

    @contextmanager
    def transaction(
        self, user: str, team: uuid.UUID | None = None, person: uuid.UUID | None = None
    ) -> Iterator[psycopg.Connection]:
        """One transaction, begun the way our services begin it. It is saved at the end, unless there is an error."""
        with self.connect(user) as connection:
            set_identity(connection, team, person)
            yield connection

    def migrator_address(self) -> URL:
        return URL.create("postgresql+psycopg", MIGRATOR, PASSWORD, "127.0.0.1", self.port, self.name)


def describe_environment(database: Database) -> dict[str, str]:
    """The settings of a control plane that uses this database."""
    return {
        "CONTROL_PLANE_DATABASE_PORT": str(database.port),
        "CONTROL_PLANE_DATABASE_NAME": database.name,
        "CONTROL_APP_DB_PASSWORD": PASSWORD,
        "CONTROL_PLATFORM_DB_PASSWORD": PASSWORD,
        "CONTROL_SNAPSHOT_DB_PASSWORD": PASSWORD,
        "TOMATO_GATEWAY_TOKEN": GATEWAY_TOKEN,
    }


def set_identity(connection: psycopg.Connection, team: uuid.UUID | None, person: uuid.UUID | None = None) -> None:
    """Set the team and the person for the current transaction only. That is what the last argument, true, says."""
    if team is not None:
        connection.execute("SELECT set_config('app.team', %s, true)", [str(team)])
    if person is not None:
        connection.execute("SELECT set_config('app.person', %s, true)", [str(person)])


@contextmanager
def run_server() -> Iterator[int]:
    """Start the server, give its port, and stop it at the end."""
    container = docker(
        *("run", "--detach", "--rm", "--publish", "127.0.0.1::5432", "--tmpfs", "/var/lib/postgresql/data"),
        *("--env", f"POSTGRES_PASSWORD={PASSWORD}", read_postgres_image(), "-c", "fsync=off"),
    )
    try:
        port = int(docker("port", container, "5432").rsplit(":", 1)[1])
        wait_until_ready(port)
        yield port
    finally:
        docker("stop", "--time", "1", container)


def read_postgres_image() -> str:
    """Use the version that compose.yaml names, so that tests and services never differ."""
    # "    image: pgvector/pgvector:1.0.0-pg17-bookworm"  ->  "pgvector/pgvector:1.0.0-pg17-bookworm"
    match = re.search(r"image: (pgvector/\S+)", (REPOSITORY / "compose.yaml").read_text(encoding="utf-8"))
    assert match is not None
    return match[1]


def docker(*arguments: str) -> str:
    result = subprocess.run(["docker", *arguments], capture_output=True, text=True)  # noqa: S603, S607
    if result.returncode != 0:
        pytest.fail(f"These tests need Docker. It said: {result.stderr.strip()}")
    return result.stdout.strip()


def wait_until_ready(port: int) -> None:
    deadline = time.monotonic() + 60
    while True:
        try:
            psycopg.connect(host="127.0.0.1", port=port, user="postgres", password=PASSWORD, connect_timeout=2).close()
            return
        except psycopg.OperationalError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.2)


def create_database(port: int, name: str) -> Database:
    """Create an empty database and prepare it, exactly as "python -m control_plane.database" does."""
    with psycopg.connect(
        host="127.0.0.1", port=port, user="postgres", password=PASSWORD, autocommit=True
    ) as administrator:
        administrator.execute(f"CREATE DATABASE {name}")  # noqa: S608

    environment = {password_variable(user): PASSWORD for user in [MIGRATOR, *SERVICES]}
    database = Database(port, name)
    with database.connect("postgres") as administrator:
        prepare_server(administrator, environment)
    return database
