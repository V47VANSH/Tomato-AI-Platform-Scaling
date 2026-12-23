"""Is the service told the truth about its database?"""

import asyncio

import pytest
from control_plane.database.connection import connect, is_database_ready
from control_plane.settings import Settings

from .throwaway_server import Database, create_database, describe_environment

USERS = ["CONTROL_APP", "CONTROL_PLATFORM", "CONTROL_SNAPSHOT"]


def ask(monkeypatch: pytest.MonkeyPatch, database: Database, wrong_password_for: str = "") -> bool:
    for name, value in describe_environment(database).items():
        monkeypatch.setenv(name, value)
    if wrong_password_for:
        monkeypatch.setenv(f"{wrong_password_for}_DB_PASSWORD", "a-wrong-password")

    async def ask_once() -> bool:
        connections = connect(Settings())
        try:
            return await is_database_ready(connections)
        finally:
            await connections.close()

    return asyncio.run(ask_once())


def test_ready_when_the_tables_are_there(monkeypatch: pytest.MonkeyPatch, database: Database) -> None:
    assert ask(monkeypatch, database)


@pytest.mark.parametrize("user", USERS)
def test_not_ready_with_a_wrong_password(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, database: Database, user: str
) -> None:
    assert not ask(monkeypatch, database, wrong_password_for=user)

    reason = str(vars(caplog.records[0])["reason"])
    assert "password authentication failed" in reason
    assert "a-wrong-password" not in reason


def test_not_ready_before_the_migrations(monkeypatch: pytest.MonkeyPatch, server_port: int) -> None:
    assert not ask(monkeypatch, create_database(server_port, "without_tables"))
