from control_plane.apps import create_internal_app, create_public_app
from fastapi.testclient import TestClient


def test_both_apps_say_they_are_healthy() -> None:
    for app in (create_public_app(), create_internal_app()):
        answer = TestClient(app).get("/health")
        assert (answer.status_code, answer.json()) == (200, {"status": "ok"})


def test_metrics_are_only_on_the_internal_app() -> None:
    assert TestClient(create_internal_app()).get("/metrics").status_code == 200
    assert TestClient(create_public_app()).get("/metrics").status_code == 404


def test_the_api_is_not_described_to_strangers() -> None:
    public = TestClient(create_public_app())

    for address in ("/docs", "/redoc", "/openapi.json"):
        assert public.get(address).status_code == 404
