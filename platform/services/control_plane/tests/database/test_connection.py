"""Is the service told the truth about its database?"""

import asyncio

import pytest
from control_plane.database.connection import create_team_engine, is_database_ready
from control_plane.settings import Settings

from .throwaway_server import PASSWORD, Database, create_database


def ask(monkeypatch: pytest.MonkeyPatch, database: Database, password: str = PASSWORD) -> bool:
    monkeypatch.setenv("CONTROL_APP_DB_PASSWORD", password)
    monkeypatch.setenv("CONTROL_PLANE_DATABASE_PORT", str(database.port))
    monkeypatch.setenv("CONTROL_PLANE_DATABASE_NAME", database.name)

    async def ask_once() -> bool:
        engine = create_team_engine(Settings())
        try:
            return await is_database_ready(engine)
        finally:
            await engine.dispose()

    return asyncio.run(ask_once())


def test_ready_when_the_tables_are_there(monkeypatch: pytest.MonkeyPatch, database: Database) -> None:
    assert ask(monkeypatch, database)


def test_not_ready_with_a_wrong_password(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, database: Database
) -> None:
    assert not ask(monkeypatch, database, "a-wrong-password")

    reason = str(vars(caplog.records[0])["reason"])
    assert "password authentication failed" in reason
    assert "a-wrong-password" not in reason


def test_not_ready_before_the_migrations(monkeypatch: pytest.MonkeyPatch, server_port: int) -> None:
    assert not ask(monkeypatch, create_database(server_port, "without_tables"))
