import base64

import httpx2
import pytest
from control_plane.__main__ import create_console
from control_plane.api.person_access import check_every_address_has_a_rule, list_addresses
from control_plane.api.service_access import ServiceAccess
from control_plane.apps import create_internal_app, create_public_app
from control_plane.clients.channels import connect_channels
from control_plane.clients.login_service import connect_login_service
from control_plane.clients.names import look_up
from control_plane.clients.tool_gateway import ToolGateway, connect_tool_gateway
from control_plane.database.connection import Database, connect
from control_plane.describe_api import FILE, describe
from control_plane.domain.passes import PassKeys
from control_plane.repositories.settings_in_redis import connect_redis
from control_plane.services.alerts import AlertChannels
from control_plane.services.gateway_settings import GatewaySettings
from control_plane.services.health import HealthCheck
from control_plane.settings import Settings
from fastapi import APIRouter, FastAPI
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
    alert_channels = AlertChannels([b"k" * 32], connect_channels(look_up, allows_private=False))
    tool_gateway = ToolGateway(connect_tool_gateway("http://127.0.0.1:1"), "only-for-tests")
    login = connect_login_service("")
    redis = connect_redis("redis://127.0.0.1:1")
    health = HealthCheck(httpx2.AsyncClient(), redis, database.platform, database.all_traces, {})
    console = create_console(Settings(), database, login, PassKeys(""), alert_channels, tool_gateway, health)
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
    """In a router, as all our addresses are. FastAPI does not list those together with the app's own."""
    forgetful = APIRouter(prefix="/api/teams/{team_id}")
    forgetful.add_api_route("/open", lambda: None)
    app = FastAPI()
    app.include_router(forgetful)
    with pytest.raises(RuntimeError, match="GET /api/teams/{team_id}/open does not say who may use it"):
        check_every_address_has_a_rule(app)


def test_finding_no_address_at_all_is_a_mistake_too() -> None:
    app = FastAPI()
    app.add_api_route("/health", lambda: None)
    with pytest.raises(RuntimeError, match="nothing was checked"):
        check_every_address_has_a_rule(app)


def test_the_check_sees_every_address_of_the_console(public: TestClient) -> None:
    """As many as the description of the API has, which FastAPI makes in its own way."""
    app = public.app
    assert isinstance(app, FastAPI)
    described = {
        (method.upper(), path)
        for path, methods in app.openapi()["paths"].items()
        for method in methods
        if path.startswith("/api/")
    }
    assert len(described) > 40
    assert {(address.method, address.path) for address in list_addresses(app)} == described


def test_the_console_knows_the_api_as_it_is() -> None:
    assert FILE.read_text(encoding="utf-8") == describe(), "please run: uv run python -m control_plane.describe_api"
