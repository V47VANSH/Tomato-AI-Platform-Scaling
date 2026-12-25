"""What we rely on at Supabase. The pretend login service, which all other tests use, must do the same.

The pretend one is always asked. A real project only by hand, because this makes an account there, and deletes it again.
In platform/, with the project that is in .env:

    REAL_LOGIN=1 uv run --env-file ../.env pytest services/control_plane/tests/integration/test_both_login_services.py
"""

import asyncio
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx2
import pytest
from control_plane.clients.login_service import LoginService, connect_login_service
from control_plane.domain.problems import Invalid
from control_plane.services.login import Login
from mock_login.app import create_mock_login
from mock_login.settings import Settings as PretendSettings

SERVICE = "real" if os.environ.get("REAL_LOGIN") == "1" else "pretend"
EMAIL = "tomato-login-test@example.com"  # nobody can own it. The same each time, so nothing is left if a run is stopped
PASSWORD = "four easy little words"  # noqa: S105
OTHER = "four easy little birds"


@dataclass(repr=False)  # so that no key gets into the output of a test that fails
class Service:
    http: httpx2.AsyncClient
    address: str
    publishable_key: str
    secret_key: str
    runner: asyncio.Runner

    @property
    def client(self) -> LoginService:
        return LoginService(self.http, self.secret_key)

    def ask(self, method: str, path: str, body: object = None, token: str = "") -> httpx2.Response:
        """As the console does it, with the key that everybody may know."""
        headers = {"apikey": self.publishable_key} | ({"Authorization": f"Bearer {token}"} if token else {})
        return self.runner.run(self.http.request(method, f"/auth/v1/{path}", json=body, headers=headers))

    def sign_in(self, password: str = PASSWORD, email: str = EMAIL) -> httpx2.Response:
        return self.ask("POST", "token?grant_type=password", {"email": email, "password": password})

    def begin_session(self) -> dict[str, Any]:
        answer = self.sign_in()
        assert answer.status_code == 200
        session: dict[str, Any] = answer.json()
        return session

    def renew(self, session: dict[str, Any]) -> httpx2.Response:
        return self.ask("POST", "token?grant_type=refresh_token", {"refresh_token": session["refresh_token"]})

    def is_ended(self, session: dict[str, Any]) -> bool:
        """The console sends people to the sign-in page after such an answer."""
        status = self.renew(session).status_code
        return 400 <= status < 500 and status != 429


@pytest.fixture(scope="module", params=[SERVICE])  # as a parameter, so that every line of the output names it
def service(request: pytest.FixtureRequest) -> Iterator[Service]:
    if request.param == "real":
        address = os.environ["SUPABASE_URL"].rstrip("/")
        keys = os.environ["SUPABASE_PUBLISHABLE_KEY"], os.environ["SUPABASE_SECRET_KEY"]
        http = connect_login_service(address)
    else:
        address, keys = "http://login.example", ("pretend-publishable", "pretend-secret")
        pretend = create_mock_login(PretendSettings(SUPABASE_URL=address))
        http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=pretend), base_url=address)
    with asyncio.Runner() as runner:
        yield Service(http, address, *keys, runner)
        runner.run(http.aclose())


@pytest.fixture(scope="module")
def account(service: Service) -> Iterator[UUID]:
    person = service.runner.run(service.client.add_account(EMAIL, PASSWORD))
    yield person
    as_admin = {"apikey": service.secret_key}
    answer = service.runner.run(service.http.delete(f"/auth/v1/admin/users/{person}", headers=as_admin))
    assert answer.status_code == 200, "the account of this test is still there"


@pytest.fixture
def person(service: Service, account: UUID) -> UUID:
    """Somebody with this password and without a session, whatever the test before has done."""
    service.runner.run(service.client.set_password(account, PASSWORD))
    return account


def test_strangers_cannot_sign_up(service: Service) -> None:
    assert service.runner.run(service.client.is_sign_up_closed())


def test_a_session_has_what_the_console_keeps(service: Service, person: UUID) -> None:
    session = service.begin_session()
    assert session["user"]["id"] == str(person)
    assert isinstance(session["refresh_token"], str)
    assert 0 < session["expires_at"] - time.time() < 24 * 3600


def test_its_token_says_who_it_is(service: Service, person: UUID) -> None:
    login = Login(service.client, issuer=f"{service.address}/auth/v1")
    token = service.begin_session()["access_token"]
    who = service.runner.run(login.identify(f"Bearer {token}"))
    assert (who.id, who.email) == (person, EMAIL)


def test_a_session_keeps_its_name_when_it_is_renewed(service: Service, person: UUID) -> None:
    """Signing out here means remembering that name. With a new name each hour, a stolen copy would live on."""
    del person
    login = Login(service.client, issuer=f"{service.address}/auth/v1")
    first = service.begin_session()
    second = service.renew(first).json()
    names = {
        service.runner.run(login.identify(f"Bearer {session['access_token']}")).session.id
        for session in (first, second)
    }
    assert len(names) == 1


def test_a_wrong_password_and_an_unknown_address_look_the_same(service: Service, person: UUID) -> None:
    del person
    refusals = [service.sign_in(OTHER), service.sign_in(email="nobody-here@example.com")]
    assert [answer.status_code for answer in refusals] == [400, 400]
    assert refusals[0].json() == refusals[1].json()


def test_a_session_goes_on_and_ends(service: Service, person: UUID) -> None:
    del person
    renewed = service.renew(service.begin_session())
    assert renewed.status_code == 200
    session = renewed.json()
    assert service.ask("POST", "logout?scope=local", token=session["access_token"]).status_code == 204
    assert service.is_ended(session)


def test_an_account_that_exists_there_is_taken_over(service: Service, person: UUID) -> None:
    before = service.begin_session()
    assert service.runner.run(service.client.add_account(EMAIL, OTHER)) == person
    assert service.is_ended(before)
    assert service.sign_in().status_code == 400
    assert service.sign_in(OTHER).status_code == 200


def test_people_choose_their_own_password(service: Service, person: UUID) -> None:
    del person
    another, session = service.begin_session(), service.begin_session()
    for refused in (PASSWORD, "short"):  # the old one again, and one that is too easy
        with pytest.raises(Invalid):
            service.runner.run(service.client.change_own_password(session["access_token"], refused))
    service.runner.run(service.client.change_own_password(session["access_token"], OTHER))
    assert service.sign_in(OTHER).status_code == 200
    assert service.is_ended(another)
    assert service.renew(session).status_code == 200  # whoever has just changed it stays signed in


def test_the_public_key_manages_nothing(service: Service, person: UUID) -> None:
    assert service.ask("GET", "admin/users").status_code in (401, 403)
    assert service.ask("DELETE", f"admin/users/{person}").status_code in (401, 403)
    assert service.sign_in().status_code == 200
