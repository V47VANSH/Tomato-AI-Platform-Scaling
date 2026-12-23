import base64

import pytest
from control_plane.api.service_access import ServiceAccess
from control_plane.apps import create_internal_app, create_public_app
from control_plane.database.connection import connect
from control_plane.services.gateway_settings import GatewaySettings
from control_plane.settings import Settings
from fastapi.testclient import TestClient


@pytest.fixture
def internal(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """The internal app, with a database that cannot be reached: nothing listens on port 1."""
    for name in ("CONTROL_APP_DB_PASSWORD", "CONTROL_PLATFORM_DB_PASSWORD", "CONTROL_SNAPSHOT_DB_PASSWORD"):
        monkeypatch.setenv(name, "only-for-tests")
    monkeypatch.setenv("TOMATO_GATEWAY_TOKEN", "only-for-tests")
    monkeypatch.setenv("CONTROL_PLANE_DATABASE_PORT", "1")
    monkeypatch.setenv("TOMATO_ENCRYPTION_KEY", base64.b64encode(b"k" * 32).decode())
    database = connect(Settings())
    access = ServiceAccess({"gateway": "only-for-tests"})
    return TestClient(create_internal_app(database, access, GatewaySettings(database.snapshot)))


@pytest.fixture
def public() -> TestClient:
    return TestClient(create_public_app())


def test_without_a_database_it_is_healthy_but_not_ready(internal: TestClient) -> None:
    health = internal.get("/health")
    ready = internal.get("/ready")

    assert (health.status_code, health.json()) == (200, {"status": "ok"})
    # The reason is in our log, and not in the answer.
    assert (ready.status_code, ready.json()) == (503, {"status": "not ready"})


def test_the_public_app_is_healthy_and_shows_nothing_internal(public: TestClient) -> None:
    assert public.get("/health").status_code == 200
    for address in ("/ready", "/metrics", "/internal/settings", "/docs", "/redoc", "/openapi.json"):
        assert public.get(address).status_code == 404


def test_the_internal_app_shows_metrics(internal: TestClient) -> None:
    assert internal.get("/metrics").status_code == 200
