import base64

import pytest
from control_plane.__main__ import create_server
from control_plane.database.connection import connect
from control_plane.settings import Settings
from fastapi import FastAPI


def test_each_engine_uses_the_settings_and_its_own_limited_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTROL_APP_DB_PASSWORD", "password-1")
    monkeypatch.setenv("CONTROL_PLATFORM_DB_PASSWORD", "password-2")
    monkeypatch.setenv("CONTROL_SNAPSHOT_DB_PASSWORD", "password-3")
    monkeypatch.setenv("TOMATO_GATEWAY_TOKEN", "a-token")
    monkeypatch.setenv("TOMATO_ENCRYPTION_KEY", base64.b64encode(b"k" * 32).decode())
    monkeypatch.setenv("CONTROL_PLANE_DATABASE_HOST", "a-host")
    monkeypatch.setenv("CONTROL_PLANE_DATABASE_PORT", "7000")
    monkeypatch.setenv("CONTROL_PLANE_DATABASE_NAME", "a-database")
    monkeypatch.setenv("CONTROL_PLANE_TELEMETRY_DATABASE_HOST", "b-host")
    monkeypatch.setenv("CONTROL_PLANE_TELEMETRY_DATABASE_PORT", "7001")
    monkeypatch.setenv("CONTROL_PLANE_TELEMETRY_DATABASE_NAME", "b-database")

    database = connect(Settings())

    addresses = {name: engine.url.render_as_string(hide_password=False) for name, engine in vars(database).items()}
    assert addresses == {
        "team": "postgresql+asyncpg://control_app:password-1@a-host:7000/a-database",
        "platform": "postgresql+asyncpg://control_platform:password-2@a-host:7000/a-database",
        "snapshot": "postgresql+asyncpg://control_snapshot:password-3@a-host:7000/a-database",
        "team_traces": "postgresql+asyncpg://control_app:password-1@b-host:7001/b-database",
        "all_traces": "postgresql+asyncpg://control_platform:password-2@b-host:7001/b-database",
    }
    assert all(engine.sync_engine.hide_parameters for engine in vars(database).values())


def test_the_server_says_nothing_about_itself_and_keeps_our_logs() -> None:
    config = create_server(FastAPI(), "127.0.0.1", 8000).config

    assert (config.host, config.port) == ("127.0.0.1", 8000)
    assert (config.log_config, config.access_log, config.server_header) == (None, False, False)
