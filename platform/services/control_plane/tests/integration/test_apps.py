import base64

import pytest
from control_plane.__main__ import create_console
from control_plane.api.person_access import check_every_address_has_a_rule
from control_plane.api.service_access import ServiceAccess
from control_plane.apps import create_internal_app, create_public_app
from control_plane.clients.login_service import connect_login_service
from control_plane.database.connection import Database, connect
from control_plane.services.gateway_settings import GatewaySettings
from control_plane.settings import Settings
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch) -> Database:
    """One that cannot be reached: nothing listens on port 1."""
    for name in ("CONTROL_APP_DB_PASSWORD", "CONTROL_PLATFORM_DB_PASSWORD", "CONTROL_SNAPSHOT_DB_PASSWORD"):
        monkeypatch.setenv(name, "only-for-tests")
    monkeypatch.setenv("TOMATO_GATEWAY_TOKEN", "only-for-tests")
    monkeypatch.setenv("CONTROL_PLANE_DATABASE_PORT", "1")
    monkeypatch.setenv("TOMATO_ENCRYPTION_KEY", base64.b64encode(b"k" * 32).decode())
    return connect(Settings())


@pytest.fixture
def internal(database: Database) -> TestClient:
    access = ServiceAccess({"gateway": "only-for-tests"})
    return TestClient(create_internal_app(database, access, GatewaySettings(database.snapshot)))


@pytest.fixture
def public(database: Database) -> TestClient:
    """As it is without the address of a login service."""
    console = create_console(Settings(), database, connect_login_service(""))
    return TestClient(create_public_app(console), raise_server_exceptions=False)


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


def test_without_a_login_service_the_console_says_what_is_missing(public: TestClient) -> None:
    refusal = public.get("/api/me", headers={"Authorization": "Bearer something"})
    assert (refusal.status_code, refusal.json()["code"]) == (503, "unavailable")
    assert "SUPABASE_URL" in refusal.json()["detail"]


def test_an_address_that_forgot_its_rule_stops_the_start() -> None:
    app = FastAPI()
    app.add_api_route("/health", lambda: None)
    check_every_address_has_a_rule(app)
    app.add_api_route("/api/teams/{team_id}/open", lambda: None)
    with pytest.raises(RuntimeError, match="/api/teams/{team_id}/open does not say who may use it"):
        check_every_address_has_a_rule(app)
