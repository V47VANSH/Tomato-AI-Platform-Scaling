"""What we ask the login service, and what we make of its answers. The pretend one runs in the same process."""

import asyncio
from collections.abc import Awaitable, Callable
from uuid import UUID, uuid4

import httpx2
import pytest
from control_plane.clients.login_service import LoginService, connect_login_service
from control_plane.domain.problems import Invalid, Unavailable
from mock_login.accounts import Accounts, Refusal
from mock_login.app import create_mock_login
from mock_login.settings import Settings

ADDRESS = "http://login.example"
EMAIL = "asha@tomato.example"
PASSWORD = "a first password"
Answer = Callable[[httpx2.Request], httpx2.Response]


class Project:
    """A pretend project at the login service, and our client for it."""

    def __init__(self, *, sign_up_open: bool = False, key: str = "pretend-secret") -> None:
        app = create_mock_login(Settings(SUPABASE_URL=ADDRESS, sign_up_open=sign_up_open))
        self.accounts: Accounts = app.state.accounts
        self.tokens = app.state.tokens
        http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=ADDRESS)
        self.client = LoginService(http, key)


@pytest.fixture
def project() -> Project:
    return Project()


def run[Result](work: Awaitable[Result]) -> Result:
    async def wait() -> Result:
        return await work

    return asyncio.run(wait())


def can_sign_in(project: Project, email: str, password: str) -> bool:
    try:
        project.accounts.sign_in(email, password)
    except Refusal:
        return False
    return True


def test_its_public_keys_come_by_their_id(project: Project) -> None:
    keys = run(project.client.read_keys())
    named = project.tokens.describe_public_key()["kid"]
    assert [(name, key.key_id, key.algorithm_name) for name, key in keys.items()] == [(named, named, "ES256")]


@pytest.mark.parametrize("is_open", [True, False])
def test_whether_strangers_can_sign_up(is_open: bool) -> None:
    assert run(Project(sign_up_open=is_open).client.is_sign_up_closed()) is not is_open


@pytest.mark.parametrize("answer", [{}, {"disable_signup": None}, {"disable_signup": 1}, {"disable_signup": "true"}])
def test_an_unclear_answer_about_sign_up_counts_as_open(answer: dict[str, object]) -> None:
    assert run(answering(lambda _: httpx2.Response(200, json=answer)).is_sign_up_closed()) is False


def test_a_new_account(project: Project) -> None:
    person = run(project.client.add_account(EMAIL, PASSWORD))
    assert project.accounts.get(person).email == EMAIL
    assert can_sign_in(project, EMAIL, PASSWORD)


def test_an_account_that_is_there_already_is_taken_over(project: Project) -> None:
    """The search finds addresses that only contain the right one, before it and after it."""
    others = [project.accounts.add(email, "some password") for email in (f"a{EMAIL}", f"z{EMAIL}")]
    there = project.accounts.add(EMAIL.upper(), "an old password")
    others.append(project.accounts.add(f"{EMAIL}.in", "some password"))
    assert run(project.client.add_account(EMAIL, PASSWORD)) == there.id
    assert can_sign_in(project, EMAIL, PASSWORD)
    assert all(can_sign_in(project, other.email, "some password") for other in others)


def test_a_password_that_it_refuses_is_explained_in_its_words(project: Project) -> None:
    person = project.accounts.add(EMAIL, PASSWORD)
    token = project.tokens.make(person)
    with pytest.raises(Invalid, match="at least 8 characters"):
        run(project.client.add_account("new@tomato.example", "short"))
    with pytest.raises(Invalid, match="at least 8 characters"):
        run(project.client.change_own_password(token, "short"))
    with pytest.raises(Invalid, match="different from the old password"):
        run(project.client.change_own_password(token, PASSWORD))


def test_a_password_is_replaced_and_all_sessions_end(project: Project) -> None:
    person = project.accounts.add(EMAIL, PASSWORD)
    _, _, renews = project.accounts.sign_in(EMAIL, PASSWORD)
    run(project.client.set_password(person.id, "a second password"))
    assert can_sign_in(project, EMAIL, "a second password")
    assert not can_sign_in(project, EMAIL, PASSWORD)
    with pytest.raises(Refusal):
        project.accounts.renew(renews)


def test_a_person_changes_their_own_password(project: Project) -> None:
    person = project.accounts.add(EMAIL, PASSWORD)
    other = project.accounts.add(f"z{EMAIL}", PASSWORD)
    run(project.client.change_own_password(project.tokens.make(person), "a password of my own"))
    assert can_sign_in(project, EMAIL, "a password of my own")
    assert can_sign_in(project, other.email, PASSWORD)


# What it is sent


def answering(answer: Answer) -> LoginService:
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(answer), base_url=ADDRESS)
    return LoginService(http, "pretend-secret")


def test_accounts_count_as_confirmed_because_nobody_gets_a_mail() -> None:
    sent: list[bytes] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request.content)
        return httpx2.Response(200, json={"id": str(uuid4())})

    run(answering(answer).add_account(EMAIL, PASSWORD))
    run(answering(answer).set_password(uuid4(), PASSWORD))
    assert ['"email_confirm":true' in body.decode().replace(" ", "") for body in sent] == [True, True]


# When it does not work. No message may contain an address, a password or a key, because they end up in our logs.

PERSON = UUID("0190a1c0-0000-7000-8000-000000000001")
EVERY_QUESTION: dict[str, Callable[[LoginService], Awaitable[object]]] = {
    "/auth/v1/.well-known": lambda service: service.read_keys(),
    "/auth/v1": lambda service: service.is_sign_up_closed(),
    "/auth/v1/admin": lambda service: service.add_account(EMAIL, PASSWORD),
    "/auth/v1/admin/users": lambda service: service.set_password(PERSON, PASSWORD),
    "/auth/v1/": lambda service: service.change_own_password("a.good.token", PASSWORD),
}


def check_says_only_that_it_is_away(service: LoginService, address: str, status: str) -> None:
    with pytest.raises(Unavailable, match="cannot be reached right now") as problem:
        run(EVERY_QUESTION[address](service))
    cause = str(problem.value.__cause__)
    assert status in cause
    assert not any(secret in f"{problem.value} {cause}" for secret in (EMAIL, PASSWORD, str(PERSON), "pretend-secret"))
    if status:
        assert cause.endswith(f"{address.rstrip('/')}: {status}")


@pytest.mark.parametrize("address", EVERY_QUESTION)
@pytest.mark.parametrize("status", [302, 401, 403, 404, 421, 423, 429, 500])
def test_any_other_answer_means_that_it_does_not_work(address: str, status: int) -> None:
    message = {"msg": f"{EMAIL} {PASSWORD}"}
    check_says_only_that_it_is_away(
        answering(lambda _: httpx2.Response(status, json=message)), address, status=str(status)
    )


@pytest.mark.parametrize("address", EVERY_QUESTION)
def test_a_broken_connection_means_the_same(address: str) -> None:
    def break_off(_: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("no route")

    check_says_only_that_it_is_away(answering(break_off), address, status="")


def test_with_a_wrong_key_nothing_works() -> None:
    with pytest.raises(Unavailable):
        run(Project(key="pretend-publishable").client.add_account(EMAIL, PASSWORD))


def test_an_account_that_vanished_in_between_is_not_guessed() -> None:
    """It said "this address exists", and a moment later nobody has it."""

    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST":
            return httpx2.Response(422, json={"error_code": "email_exists"})
        return httpx2.Response(200, json={"users": [{"id": str(PERSON), "email": f"x{EMAIL}"}]})

    with pytest.raises(Unavailable):
        run(answering(answer).add_account(EMAIL, PASSWORD))


@pytest.mark.parametrize("code", ["a_new_one", "something_new", None])
def test_a_refusal_without_words_still_says_something(code: str | None) -> None:
    def answer(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(422, json={"error_code": code})

    with pytest.raises(Invalid, match="does not accept this password"):
        run(answering(answer).add_account(EMAIL, PASSWORD))


def test_nobody_waits_longer_than_five_seconds() -> None:
    http = connect_login_service(ADDRESS)
    assert (str(http.base_url).rstrip("/"), http.timeout) == (ADDRESS, httpx2.Timeout(5))
