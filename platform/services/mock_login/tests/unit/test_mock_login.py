"""The pretend login service must refuse what the real one refuses. Otherwise tests would prove something false."""

from collections.abc import Callable
from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from mock_login.app import create_mock_login
from mock_login.settings import Settings
from pydantic import SecretStr

EMAIL = "admin@tomato.example"
PASSWORD = "a-good-password"
ADDRESS = "http://login.example"
Headers = dict[str, str]

PUBLIC: Headers = {"apikey": "pretend-publishable"}
SECRET: Headers = {"apikey": "pretend-secret"}


@pytest.fixture
def client() -> TestClient:
    settings = Settings(SUPABASE_URL=ADDRESS, TOMATO_FIRST_ADMIN_EMAIL=EMAIL, first_password=SecretStr(PASSWORD))
    return TestClient(create_mock_login(settings))


def sign_in(client: TestClient, email: str = EMAIL, password: str = PASSWORD) -> Response:
    body = {"email": email, "password": password}
    return client.post("/auth/v1/token?grant_type=password", json=body, headers=PUBLIC)


def test_a_session_begins_goes_on_and_ends(client: TestClient) -> None:
    session = sign_in(client).json()
    person = {**PUBLIC, "Authorization": f"Bearer {session['access_token']}"}
    assert client.get("/auth/v1/user", headers=person).json()["email"] == EMAIL
    assert session["expires_in"] == 3600

    def renew(token: str) -> Response:
        return client.post("/auth/v1/token?grant_type=refresh_token", json={"refresh_token": token}, headers=PUBLIC)

    renewed = renew(session["refresh_token"])
    assert renewed.status_code == 200
    assert renew(session["refresh_token"]).status_code == 400  # each one works once
    assert client.post("/auth/v1/logout", headers=person).status_code == 204
    assert renew(renewed.json()["refresh_token"]).status_code == 400


def test_a_token_can_be_checked_with_the_public_key(client: TestClient) -> None:
    token = sign_in(client).json()["access_token"]
    keys = jwt.PyJWKSet.from_dict(client.get("/auth/v1/.well-known/jwks.json").json())
    key = keys[jwt.get_unverified_header(token)["kid"]]
    claims = jwt.decode(token, key, algorithms=["ES256"], audience="authenticated", issuer=f"{ADDRESS}/auth/v1")
    assert claims["email"] == EMAIL


@pytest.mark.parametrize(("email", "password"), [(EMAIL, "wrong"), ("nobody@example.com", PASSWORD), (EMAIL, "")])
def test_a_wrong_password_and_an_unknown_address_look_the_same(client: TestClient, email: str, password: str) -> None:
    refusal = sign_in(client, email, password)
    assert (refusal.status_code, refusal.json()["error_code"]) == (400, "invalid_credentials")


def test_an_admin_adds_changes_and_removes_an_account(client: TestClient) -> None:
    account = {"email": "Ravi@Example.com", "password": "temporary-1"}
    person = client.post("/auth/v1/admin/users", json=account, headers=SECRET).json()["id"]
    again = client.post("/auth/v1/admin/users", json=account, headers=SECRET)
    assert (again.status_code, again.json()["error_code"]) == (422, "email_exists")
    found = client.get("/auth/v1/admin/users", params={"filter": "ravi@example.com"}, headers=SECRET).json()
    assert [user["id"] for user in found["users"]] == [person]

    session = sign_in(client, "ravi@example.com", "temporary-1").json()
    change = client.put(f"/auth/v1/admin/users/{person}", json={"password": "temporary-2"}, headers=SECRET)
    assert change.status_code == 200
    assert sign_in(client, "ravi@example.com", "temporary-1").status_code == 400
    ended = {"refresh_token": session["refresh_token"]}
    assert client.post("/auth/v1/token?grant_type=refresh_token", json=ended, headers=PUBLIC).status_code == 400

    assert client.delete(f"/auth/v1/admin/users/{person}", headers=SECRET).status_code == 200
    assert sign_in(client, "ravi@example.com", "temporary-2").status_code == 400
    assert client.delete(f"/auth/v1/admin/users/{person}", headers=SECRET).status_code == 404


def test_people_change_their_own_password_and_stay_signed_in(client: TestClient) -> None:
    other = sign_in(client).json()
    session = sign_in(client).json()
    person = {**PUBLIC, "Authorization": f"Bearer {session['access_token']}"}

    def change(password: str) -> tuple[int, str | None]:
        answer = client.put("/auth/v1/user", json={"password": password}, headers=person)
        return answer.status_code, answer.json().get("error_code")

    assert change(PASSWORD) == (422, "same_password")
    assert change("short") == (422, "weak_password")
    assert change("another-password") == (200, None)
    assert sign_in(client, password="another-password").status_code == 200
    for token, status in ((session["refresh_token"], 200), (other["refresh_token"], 400)):
        answer = client.post("/auth/v1/token?grant_type=refresh_token", json={"refresh_token": token}, headers=PUBLIC)
        assert answer.status_code == status


def test_nothing_works_without_the_right_key(client: TestClient) -> None:
    calls: list[Callable[[Headers], Response]] = [
        lambda headers: client.get("/auth/v1/settings", headers=headers),
        lambda headers: client.post("/auth/v1/token?grant_type=password", json={}, headers=headers),
    ]
    for call in calls:
        assert call({}).status_code == 401
        assert call({"apikey": "wrong"}).status_code == 401
    for headers in ({}, PUBLIC):
        assert client.get("/auth/v1/admin/users", headers=headers).status_code == 403


def test_a_token_that_ended_is_refused() -> None:
    settings = Settings(
        TOMATO_FIRST_ADMIN_EMAIL=EMAIL, first_password=SecretStr(PASSWORD), token_lifetime=timedelta(seconds=-1)
    )
    client = TestClient(create_mock_login(settings))
    person = {**PUBLIC, "Authorization": f"Bearer {sign_in(client).json()['access_token']}"}
    assert client.get("/auth/v1/user", headers=person).status_code == 403


@pytest.mark.parametrize("is_open", [True, False])
def test_it_says_whether_strangers_can_sign_up(is_open: bool) -> None:
    client = TestClient(create_mock_login(Settings(sign_up_open=is_open)))
    assert client.get("/auth/v1/settings", headers=PUBLIC).json()["disable_signup"] == (not is_open)


def test_the_first_account_has_the_same_id_after_a_restart(client: TestClient) -> None:
    first = sign_in(client).json()["user"]["id"]
    settings = Settings(TOMATO_FIRST_ADMIN_EMAIL=EMAIL, first_password=SecretStr(PASSWORD))
    assert sign_in(TestClient(create_mock_login(settings))).json()["user"]["id"] == first
