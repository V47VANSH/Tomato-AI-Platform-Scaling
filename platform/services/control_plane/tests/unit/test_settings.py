import base64

import pytest
from control_plane.settings import Settings, read_parts
from pydantic import ValidationError

# The settings without a default.
SECRETS = [
    "CONTROL_APP_DB_PASSWORD",
    "CONTROL_PLATFORM_DB_PASSWORD",
    "CONTROL_SNAPSHOT_DB_PASSWORD",
    "TOMATO_GATEWAY_TOKEN",
]
KEY = base64.b64encode(b"value-of-the-encryption-key-abcd").decode()


@pytest.fixture(autouse=True)
def set_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SECRETS:
        monkeypatch.setenv(name, f"value-of-{name}")
    monkeypatch.setenv("TOMATO_ENCRYPTION_KEY", KEY)


def test_by_default_only_this_computer_can_reach_it() -> None:
    settings = Settings()

    assert (settings.host, settings.port, settings.internal_port) == ("127.0.0.1", 8000, 8001)


def test_what_opens_a_door_is_off_until_somebody_switches_it_on() -> None:
    settings = Settings()

    assert (settings.allow_private_urls, settings.eval_hooks) == (False, False)
    assert (settings.login_address, settings.first_admin_email) == ("", "")
    assert (settings.login_secret_key.get_secret_value(), settings.pass_signing_key.get_secret_value()) == ("", "")


def test_the_login_address_as_people_copy_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """It is also part of the name of who made a token, and that must fit exactly."""
    monkeypatch.setenv("SUPABASE_URL", "https://login.example/")

    assert Settings().login_address == "https://login.example"


def test_the_default_databases_are_those_of_compose_yaml() -> None:
    settings = Settings()

    database = (settings.database_host, settings.database_port, settings.database_name)
    assert database == ("127.0.0.1", 5433, "tomato")
    traces = (settings.telemetry_database_host, settings.telemetry_database_port, settings.telemetry_database_name)
    assert traces == ("127.0.0.1", 5433, "tomato_telemetry")
    assert settings.redis_url.get_secret_value() == "redis://127.0.0.1:6380/0"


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


@pytest.mark.parametrize("given", ["", "not base64!", base64.b64encode(b"too short").decode()])
def test_it_does_not_start_with_a_wrong_encryption_key(monkeypatch: pytest.MonkeyPatch, given: str) -> None:
    monkeypatch.setenv("TOMATO_ENCRYPTION_KEY", given)

    with pytest.raises(ValidationError, match="TOMATO_ENCRYPTION_KEY") as error:
        Settings()

    assert given == "" or given not in str(error.value)


def test_it_does_not_start_with_a_wrong_key_for_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TOMATO_PASS_SIGNING_KEY", "not base64!")

    with pytest.raises(ValidationError, match="TOMATO_PASS_SIGNING_KEY") as error:
        Settings()

    assert "not base64!" not in str(error.value)


def test_a_secret_is_not_printed_by_mistake(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_LIMITS_URL", "redis://:value-of-a-password@redis:6379/0")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "value-of-the-login-key")
    monkeypatch.setenv("TOMATO_PASS_SIGNING_KEY", KEY)

    printed = repr(Settings())

    assert "value-of-" not in printed
    assert KEY not in printed


def test_the_other_parts_of_the_platform() -> None:
    text = "gateway-1=http://gateway-1:8090/ready, embedder=http://embedder:8300/health,"
    assert read_parts(text) == {
        "gateway-1": "http://gateway-1:8090/ready",
        "embedder": "http://embedder:8300/health",
    }
    assert read_parts("") == {}
    with pytest.raises(ValueError, match="TOMATO_PARTS"):
        read_parts("gateway-1")


def test_it_does_not_start_with_wrong_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TOMATO_PARTS", "gateway-1")

    with pytest.raises(ValidationError, match="TOMATO_PARTS"):
        Settings()
