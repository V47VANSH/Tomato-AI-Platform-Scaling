import pytest
from control_plane.settings import Settings
from pydantic import ValidationError

# The settings without a default.
SECRETS = [
    "CONTROL_APP_DB_PASSWORD",
    "CONTROL_PLATFORM_DB_PASSWORD",
    "CONTROL_SNAPSHOT_DB_PASSWORD",
    "TOMATO_GATEWAY_TOKEN",
]


@pytest.fixture(autouse=True)
def set_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SECRETS:
        monkeypatch.setenv(name, f"value-of-{name}")


def test_by_default_only_this_computer_can_reach_it() -> None:
    settings = Settings()

    assert (settings.host, settings.port, settings.internal_port) == ("127.0.0.1", 8000, 8001)


def test_the_default_database_is_the_one_of_compose_yaml() -> None:
    settings = Settings()

    database = (settings.database_host, settings.database_port, settings.database_name)
    assert database == ("127.0.0.1", 5433, "tomato")


def test_even_a_very_short_secret_is_passed_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Judging passwords is not our job here. Only a missing one stops the start."""
    for number, name in enumerate(SECRETS):
        monkeypatch.setenv(name, str(number))

    settings = Settings()

    given = [
        settings.control_app_password,
        settings.control_platform_password,
        settings.control_snapshot_password,
        settings.gateway_token,
    ]
    assert [secret.get_secret_value() for secret in given] == ["0", "1", "2", "3"]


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


@pytest.mark.parametrize("name", SECRETS)
@pytest.mark.parametrize("given", ["", None])
def test_it_does_not_start_without_a_secret(monkeypatch: pytest.MonkeyPatch, name: str, given: str | None) -> None:
    monkeypatch.delenv(name)
    if given is not None:
        monkeypatch.setenv(name, given)

    with pytest.raises(ValidationError, match=name):
        Settings()


def test_a_secret_is_not_printed_by_mistake() -> None:
    assert "value-of-" not in repr(Settings())
