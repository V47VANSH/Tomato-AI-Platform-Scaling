import pytest
from control_plane.settings import Settings
from pydantic import ValidationError


@pytest.fixture(autouse=True)
def set_password(monkeypatch: pytest.MonkeyPatch) -> None:
    """The only setting without a default."""
    monkeypatch.setenv("CONTROL_APP_DB_PASSWORD", "only-for-tests")


def test_by_default_only_this_computer_can_reach_it() -> None:
    settings = Settings()

    assert (settings.host, settings.port, settings.internal_port) == ("127.0.0.1", 8000, 8001)


def test_the_default_database_is_the_one_of_compose_yaml() -> None:
    settings = Settings()

    database = (settings.database_host, settings.database_port, settings.database_name)
    assert database == ("127.0.0.1", 5433, "tomato")


def test_even_a_very_short_password_is_passed_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Judging passwords is not our job here. Only a missing one stops the start."""
    monkeypatch.setenv("CONTROL_APP_DB_PASSWORD", "x")

    assert Settings().control_app_password.get_secret_value() == "x"


def test_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTROL_PLANE_PORT", "9000")
    monkeypatch.setenv("CONTROL_PLANE_LOG_LEVEL", "DEBUG")

    settings = Settings()

    assert (settings.port, settings.log_level) == (9000, "DEBUG")


def test_an_error_does_not_print_the_wrong_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTROL_PLANE_PORT", "a-password-in-the-wrong-place")

    with pytest.raises(ValidationError) as error:
        Settings()

    assert "port" in str(error.value)
    assert "a-password-in-the-wrong-place" not in str(error.value)


@pytest.mark.parametrize("given", ["", None])
def test_it_does_not_start_without_a_password(monkeypatch: pytest.MonkeyPatch, given: str | None) -> None:
    monkeypatch.delenv("CONTROL_APP_DB_PASSWORD")
    if given is not None:
        monkeypatch.setenv("CONTROL_APP_DB_PASSWORD", given)

    with pytest.raises(ValidationError, match="CONTROL_APP_DB_PASSWORD"):
        Settings()


def test_a_password_is_not_printed_by_mistake() -> None:
    assert "only-for-tests" not in repr(Settings())
