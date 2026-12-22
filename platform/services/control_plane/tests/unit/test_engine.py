import pytest
from control_plane.__main__ import create_server
from control_plane.apps import create_public_app
from control_plane.database.connection import create_team_engine
from control_plane.settings import Settings


def test_the_engine_uses_the_settings_and_the_limited_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTROL_APP_DB_PASSWORD", "a-password")
    monkeypatch.setenv("CONTROL_PLANE_DATABASE_HOST", "a-host")
    monkeypatch.setenv("CONTROL_PLANE_DATABASE_PORT", "7000")
    monkeypatch.setenv("CONTROL_PLANE_DATABASE_NAME", "a-database")

    engine = create_team_engine(Settings())

    address = "postgresql+asyncpg://control_app:a-password@a-host:7000/a-database"
    assert engine.url.render_as_string(hide_password=False) == address
    assert engine.sync_engine.hide_parameters


def test_the_server_says_nothing_about_itself_and_keeps_our_logs() -> None:
    config = create_server(create_public_app(), "127.0.0.1", 8000).config

    assert (config.host, config.port) == ("127.0.0.1", 8000)
    assert (config.log_config, config.access_log, config.server_header) == (None, False, False)
