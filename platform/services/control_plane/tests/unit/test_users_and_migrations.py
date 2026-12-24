"""Preparing the database, as far as it can be tested without one."""

import json
from pathlib import Path

import pytest
from control_plane.database.__main__ import main
from control_plane.database.migrate import create_config
from control_plane.database.sql_files import MIGRATIONS, TELEMETRY_VERSIONS, VERSIONS
from control_plane.database.users import FUNCTION_OWNER, MIGRATOR, SERVICES, password_variable
from sqlalchemy import make_url


def test_the_name_of_a_password_variable() -> None:
    assert password_variable("control_app") == "CONTROL_APP_DB_PASSWORD"


def test_no_user_is_listed_twice() -> None:
    users = [MIGRATOR, FUNCTION_OWNER, *SERVICES]

    assert len(users) == len(set(users))


def test_the_address_is_not_among_the_options_that_alembic_prints() -> None:
    address = make_url("postgresql+psycopg://migrator:a-password@localhost/tomato")
    config = create_config(address)

    assert config.attributes["address"] is address
    assert config.get_main_option("script_location") == str(MIGRATIONS)
    assert "a-password" not in str(config.file_config.items("alembic"))


@pytest.mark.parametrize("versions", [VERSIONS, TELEMETRY_VERSIONS])
def test_every_migration_can_be_taken_back(versions: Path) -> None:
    folders = sorted(versions.glob("sql_*"))

    assert len(folders) == len(list(versions.glob("[0-9]*.py"))) >= 1
    for folder in folders:
        assert (folder / "undo.sql").exists(), folder.name
        assert list(folder.glob("1_*.sql")), folder.name


@pytest.mark.parametrize("missing", ["DATABASE_URL", "TELEMETRY_DATABASE_URL", "MIGRATOR_DB_PASSWORD"])
@pytest.mark.parametrize("value", [None, ""])
def test_a_missing_setting_is_named(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], missing: str, value: str | None
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://tomato:a-password@localhost/tomato")
    monkeypatch.setenv("TELEMETRY_DATABASE_URL", "postgresql://tomato:a-password@localhost/tomato_telemetry")
    monkeypatch.setenv("MIGRATOR_DB_PASSWORD", "another-password")
    if value is None:
        monkeypatch.delenv(missing)
    else:
        monkeypatch.setenv(missing, value)

    assert main() == 1
    message = json.loads(capsys.readouterr().out)["message"]
    assert message == f"{missing} is not set. Copy it from .env.example to .env"
