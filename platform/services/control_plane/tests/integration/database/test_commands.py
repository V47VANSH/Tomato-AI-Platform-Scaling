"""The two commands as they are really used: each in a process of its own, against a real Postgres."""

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import psycopg
from control_plane.database.users import allow_login, create_user
from redis import Redis

from .throwaway_server import GATEWAY_TOKEN, PASSWORD, Database, describe_environment

SERVICE_PASSWORDS = {
    f"{user}_DB_PASSWORD": PASSWORD for user in ["MIGRATOR", "CONTROL_APP", "CONTROL_PLATFORM", "CONTROL_SNAPSHOT"]
}


def environment_with(changes: dict[str, str]) -> dict[str, str]:
    ours = ("CONTROL_", "DATABASE_URL", "MIGRATOR_", "TOMATO_", "MOCK_", "REDIS_", "TELEMETRY_")
    return {name: value for name, value in os.environ.items() if not name.startswith(ours)} | changes


def prepare_database(
    database: Database, password: str = PASSWORD, changes: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    server = f"postgresql://postgres:{password}@127.0.0.1:{database.port}"
    addresses = {
        "DATABASE_URL": f"{server}/{database.name}",
        "TELEMETRY_DATABASE_URL": f"{server}/tomato_telemetry",
    }
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "control_plane.database"],
        env=environment_with({**addresses, **SERVICE_PASSWORDS, **(changes or {})}),
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_an_empty_database_is_prepared_and_a_ready_one_left_alone(server_port: int, telemetry: Database) -> None:
    with psycopg.connect(
        host="127.0.0.1", port=server_port, user="postgres", password=PASSWORD, autocommit=True
    ) as administrator:
        administrator.execute("CREATE DATABASE by_command")
    database = Database(server_port, "by_command")

    first, second = prepare_database(database), prepare_database(database)

    assert (first.returncode, second.returncode) == (0, 0), first.stdout + second.stdout
    assert "Running upgrade" in first.stdout
    assert "Running upgrade" not in second.stdout
    assert PASSWORD not in first.stdout + first.stderr
    with database.transaction("control_snapshot") as snapshot:
        assert snapshot.execute("SELECT slug FROM control.teams").fetchall() == [("platform",)]
        assert snapshot.execute("SELECT name FROM control.providers WHERE name = 'groq'").fetchall() == [("groq",)]
        assert snapshot.execute("SELECT name FROM control.providers WHERE is_test").fetchall() == []

    with_mock = prepare_database(database, changes={"MOCK_PROVIDER_URL": "http://mock.example/v1"})

    assert with_mock.returncode == 0, with_mock.stdout
    with database.transaction("control_snapshot") as snapshot:
        mocks = snapshot.execute("SELECT DISTINCT base_url FROM control.providers WHERE is_test").fetchall()
        assert mocks == [("http://mock.example/v1",)]


def test_a_missing_password_is_named_before_anything_is_changed(database: Database) -> None:
    result = prepare_database(database, changes={"CONTROL_PLATFORM_DB_PASSWORD": ""})

    assert result.returncode == 1
    assert "CONTROL_PLATFORM_DB_PASSWORD is not set" in result.stdout
    assert "users are ready" not in result.stdout


def test_a_wrong_password_ends_with_a_reason_and_without_the_password(database: Database) -> None:
    result = prepare_database(database, "a-wrong-password")

    assert result.returncode == 1
    assert "password authentication failed" in result.stdout
    assert "a-wrong-password" not in result.stdout + result.stderr


def find_free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def read_status(address: str) -> int:
    try:
        with urllib.request.urlopen(address, timeout=5) as answer:  # noqa: S310
            return int(answer.status)
    except urllib.error.HTTPError as error:
        with error:
            return error.code


def wait_for(address: str) -> None:
    deadline = time.monotonic() + 30
    while True:
        try:
            read_status(address)
            return
        except (urllib.error.URLError, ConnectionError):
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)


def wait_for_copy(redis_port: int) -> bytes:
    deadline = time.monotonic() + 10
    with Redis(port=redis_port, db=1) as redis:
        while time.monotonic() < deadline:
            copy = redis.get("tomato:settings")
            if copy is not None:
                assert isinstance(copy, bytes)
                return copy
            time.sleep(0.05)
    raise AssertionError("no copy of the settings arrives in Redis")


def test_the_service_runs_on_two_ports_and_puts_its_settings_into_redis(database: Database, redis_port: int) -> None:
    public, internal = find_free_port(), find_free_port()
    settings = {
        "CONTROL_PLANE_PORT": str(public),
        "CONTROL_PLANE_INTERNAL_PORT": str(internal),
        "REDIS_LIMITS_URL": f"redis://127.0.0.1:{redis_port}/1",
        **describe_environment(database),
    }
    service = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "control_plane"],
        env=environment_with(settings),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        wait_for(f"http://127.0.0.1:{internal}/health")
        wait_for(f"http://127.0.0.1:{public}/health")
        answers = [read_status(f"http://127.0.0.1:{port}/ready") for port in (public, internal)]
        copy = wait_for_copy(redis_port)
    finally:
        service.terminate()
        output, _ = service.communicate(timeout=20)

    assert answers == [404, 200], output
    assert copy.startswith(b"tomato-settings-1")
    assert PASSWORD not in output
    assert GATEWAY_TOKEN not in output


def test_the_service_does_not_start_without_its_password() -> None:
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "control_plane"],
        env=environment_with({}),
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode != 0
    assert "CONTROL_APP_DB_PASSWORD" in result.stdout


def test_a_user_can_log_in_only_after_getting_a_password(database: Database) -> None:
    def can_log_in() -> bool:
        row = administrator.execute("SELECT rolcanlogin FROM pg_roles WHERE rolname = 'newcomer'").fetchone()
        return row == (True,)

    with database.connect("postgres") as administrator:
        create_user(administrator, "newcomer")
        before = can_log_in()
        allow_login(administrator, "newcomer", PASSWORD)
        create_user(administrator, "newcomer")  # running the command again does not lock anybody out
        after = can_log_in()
        administrator.rollback()

    assert (before, after) == (False, True)
