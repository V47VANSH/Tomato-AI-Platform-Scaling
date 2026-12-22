import pytest
from control_plane.settings import Settings
from pydantic import ValidationError


def test_by_default_only_this_computer_can_reach_it() -> None:
    settings = Settings()

    assert (settings.host, settings.port, settings.internal_port) == ("127.0.0.1", 8000, 8001)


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
