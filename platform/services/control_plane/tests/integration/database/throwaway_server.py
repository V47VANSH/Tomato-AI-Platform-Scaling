"""A Postgres and a Redis server only for these tests. They start empty, live in memory and disappear at the end.

The tests log in as each real database user, so they need passwords, and a server whose users they may change. That is
why they do not use the databases of compose.yaml.
"""

import base64
import os
import re
import subprocess
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import psycopg
import pytest
from control_plane.database.users import MAIN, MIGRATOR, SERVICES, Layout, password_variable, prepare_server
from control_plane.settings import Settings
from redis import Redis
from redis.backoff import ConstantBackoff
from redis.retry import Retry
from sqlalchemy import URL

REPOSITORY = Path(__file__).resolve().parents[6]
PASSWORD = "only-for-tests"
GATEWAY_TOKEN = "the-gateway-in-tests"
ENCRYPTION_KEY = base64.b64encode(b"k" * 32).decode()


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

    def wait_until_somebody_waits(self) -> None:
        """For the end of a transaction that a test holds open. So two things happen at once, without any luck."""
        with self.connect("postgres") as administrator:
            for _ in range(100):
                if administrator.execute("SELECT FROM pg_locks WHERE NOT granted").fetchone() is not None:
                    return
                time.sleep(0.05)
        pytest.fail("nobody waits for the open transaction")

    def migrator_address(self) -> URL:
        return URL.create("postgresql+psycopg", MIGRATOR, PASSWORD, "127.0.0.1", self.port, self.name)


def describe_environment(database: Database) -> dict[str, str]:
    """The settings of a control plane that uses this database."""
    return {
        "CONTROL_PLANE_DATABASE_PORT": str(database.port),
        "CONTROL_PLANE_DATABASE_NAME": database.name,
        "CONTROL_PLANE_TELEMETRY_DATABASE_PORT": str(database.port),
        "CONTROL_APP_DB_PASSWORD": PASSWORD,
        "CONTROL_PLATFORM_DB_PASSWORD": PASSWORD,
        "CONTROL_SNAPSHOT_DB_PASSWORD": PASSWORD,
        "TOMATO_GATEWAY_TOKEN": GATEWAY_TOKEN,
        "TOMATO_ENCRYPTION_KEY": ENCRYPTION_KEY,
        "TOMATO_PASS_SIGNING_KEY": ENCRYPTION_KEY,  # the same invented 32 bytes
    }


def make_settings(database: Database) -> Settings:
    """The same, without touching the environment of the tests."""
    with patch.dict(os.environ, describe_environment(database)):
        return Settings()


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
        *("--env", f"POSTGRES_PASSWORD={PASSWORD}", read_image("pgvector/pgvector"), "-c", "fsync=off"),
    )
    try:
        port = int(docker("port", container, "5432").rsplit(":", 1)[1])
        wait_until_ready(port)
        yield port
    finally:
        docker("stop", "--time", "1", container)


@contextmanager
def run_redis() -> Iterator[int]:
    container = docker("run", "--detach", "--rm", "--publish", "127.0.0.1::6379", read_image("redis"))
    try:
        port = int(docker("port", container, "6379").rsplit(":", 1)[1])
        with Redis(port=port, retry=Retry(ConstantBackoff(0.2), 100)) as redis:
            redis.ping()  # tries again until the server is up
        yield port
    finally:
        docker("stop", "--time", "1", container)


def read_image(name: str) -> str:
    """Use the version that compose.yaml names, so that tests and services never differ."""
    # "    image: redis:8.6-alpine"  ->  "redis:8.6-alpine"
    match = re.search(rf"image: ({name}:\S+)", (REPOSITORY / "compose.yaml").read_text(encoding="utf-8"))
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


def create_database(port: int, name: str, layout: Layout = MAIN) -> Database:
    """Create an empty database and prepare it, exactly as "python -m control_plane.database" does."""
    with psycopg.connect(
        host="127.0.0.1", port=port, user="postgres", password=PASSWORD, autocommit=True
    ) as administrator:
        administrator.execute(f"CREATE DATABASE {name}")  # noqa: S608

    environment = {password_variable(user): PASSWORD for user in [MIGRATOR, *SERVICES]}
    database = Database(port, name)
    with database.connect("postgres") as administrator:
        prepare_server(administrator, environment, layout)
    return database
