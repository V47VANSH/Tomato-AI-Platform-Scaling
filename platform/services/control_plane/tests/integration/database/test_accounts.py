"""Signing in, the first admin, and the accounts of employees."""

import asyncio
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from control_plane.clients.login_service import LoginService
from control_plane.database.migrate import migrate_forwards

from .console import FIRST_ADMIN, PLATFORM, VISITOR, ConsoleForTests, Person, run_console
from .teams import Team
from .throwaway_server import Database, create_database, make_settings

NEW = "a password of my own"


@pytest.fixture
def admin(console: ConsoleForTests) -> Person:
    return console.add_person("admin", PLATFORM, "Admin")


def create_account(console: ConsoleForTests, admin: Person, name: str = "ravi") -> dict[str, str]:
    wish = {"email": f" {name}-{uuid.uuid4().hex[:8]}@Tomato.example ", "name": name.title()}
    answer = console.client.post("/api/platform/accounts", json=wish, headers=admin.headers)
    assert answer.status_code == 201, answer.text
    created: dict[str, str] = answer.json()
    return created


# The first admin. Each of these tests needs a platform without one, so it gets a database of its own.


@pytest.fixture
def empty(server_port: int) -> Iterator[Database]:
    database = create_database(server_port, f"empty_{uuid.uuid4().hex}")
    migrate_forwards(database.migrator_address())
    yield database


def test_the_first_admin_gets_in_by_signing_in(empty: Database) -> None:
    with run_console(empty, make_settings(empty)) as console:
        admin = console.sign_in_directly(FIRST_ADMIN)
        me = console.client.get("/api/me", headers=admin.headers)
        assert me.json() == {
            "id": str(admin.id),
            "email": FIRST_ADMIN,
            "name": "first.admin",
            "must_change_password": False,
            "teams": [{"id": str(PLATFORM), "slug": "platform", "name": "Platform", "is_platform": True}],
        }
        assert console.client.get("/api/platform/accounts", headers=admin.headers).status_code == 200
        assert console.client.get("/api/me", headers=admin.headers).status_code == 200  # the second time
        assert console.read_log(None) == [("first sign-in", "user.created")]
        assert console.read_log(PLATFORM) == [("first sign-in", "member.added")]


def test_the_first_admin_gets_in_although_a_page_asks_many_things_at_once(
    empty: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real login service needs a third of a second for each answer, and the page does not wait for it."""
    is_closed = LoginService.is_sign_up_closed

    async def answer_slowly(service: LoginService) -> bool:
        await asyncio.sleep(0.2)
        return await is_closed(service)

    monkeypatch.setattr(LoginService, "is_sign_up_closed", answer_slowly)
    with run_console(empty, make_settings(empty)) as console, ThreadPoolExecutor(4) as pool:
        admin = console.sign_in_directly(FIRST_ADMIN)
        answers = pool.map(lambda _: console.ask(admin, "GET", "/api/me"), range(4))
        assert [status for status, _ in answers] == [200] * 4
        assert console.read_log(None) == [("first sign-in", "user.created")]


def test_nobody_else_gets_in_like_that(empty: Database) -> None:
    with run_console(empty, make_settings(empty)) as console:
        stranger = console.sign_in_directly("stranger@tomato.example")
        refusal = console.client.get("/api/me", headers=stranger.headers)
        assert (refusal.status_code, refusal.json()["code"]) == (403, "no_account")


def test_once_there_is_an_admin_the_address_opens_nothing(empty: Database) -> None:
    with run_console(empty, make_settings(empty)) as console:
        console.add_person("admin", PLATFORM, "Admin")
        late = console.sign_in_directly(FIRST_ADMIN)
        assert console.client.get("/api/me", headers=late.headers).status_code == 403


def test_a_disabled_admin_makes_room_for_the_first_one_again(empty: Database) -> None:
    """The way back in, if nobody can manage the platform any more. Only whoever runs the server can go it."""
    with run_console(empty, make_settings(empty)) as console:
        lost = console.add_person("admin", PLATFORM, "Admin")
        with empty.connect("postgres") as administrator:
            administrator.execute("ALTER TABLE control.users DISABLE TRIGGER an_admin_stays")
            administrator.execute("UPDATE control.users SET disabled_at = now() WHERE id = %s", [lost.id])
        admin = console.sign_in_directly(FIRST_ADMIN)
        assert console.client.get("/api/me", headers=admin.headers).status_code == 200


def test_there_is_no_first_admin_while_strangers_can_sign_up(empty: Database) -> None:
    """Anybody could make an account with that address, and would own the platform."""
    with run_console(empty, make_settings(empty), sign_up_open=True) as console:
        stranger = console.sign_in_directly(FIRST_ADMIN)
        refusal = console.client.get("/api/me", headers=stranger.headers)
        assert refusal.status_code == 503
        assert "Switch public sign-up off" in refusal.json()["detail"]
        assert console.read_log(None) == []


# Signing in


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nonsense"}, {"Authorization": "Basic YTpi"}])
def test_without_a_login_there_is_nothing_to_see(console: ConsoleForTests, headers: dict[str, str]) -> None:
    for address in ("/api/me", "/api/platform/accounts"):
        refusal = console.client.get(address, headers=headers)
        assert (refusal.status_code, refusal.json()["code"]) == (401, "not_signed_in")
        assert refusal.headers["WWW-Authenticate"] == "Bearer"


def test_a_person_sees_only_their_own_teams(console: ConsoleForTests, team_a: Team, team_b: Team) -> None:
    person = console.add_person("asha", team_a.id)
    me = console.client.get("/api/me", headers=person.headers).json()
    assert [team["id"] for team in me["teams"]] == [str(team_a.id)]


def test_a_disabled_team_is_not_offered(console: ConsoleForTests, database: Database, team_a: Team) -> None:
    person = console.add_person("asha", team_a.id)
    with database.transaction("control_platform") as platform:
        platform.execute("UPDATE control.teams SET status = 'disabled' WHERE id = %s", [team_a.id])
    assert console.client.get("/api/me", headers=person.headers).json()["teams"] == []


# From a new account to the first click


def test_a_new_account_must_change_its_password_first(console: ConsoleForTests, admin: Person) -> None:
    created = create_account(console, admin)
    ravi = console.sign_in_with(created["email"], created["temporary_password"])
    assert str(ravi.id) == created["person_id"]
    console.add_member(PLATFORM, ravi, "Viewer")

    me = console.client.get("/api/me", headers=ravi.headers).json()
    assert (me["name"], me["must_change_password"]) == ("Ravi", True)
    refusal = console.client.get("/api/platform/accounts", headers=ravi.headers)
    assert (refusal.status_code, refusal.json()["code"]) == (403, "password_change_needed")

    def change(password: str) -> tuple[int, str]:
        answer = console.client.post("/api/me/password", json={"password": password}, headers=ravi.headers)
        return answer.status_code, answer.text

    assert change("too short 1")[0] == 422
    status, text = change(created["temporary_password"])
    assert (status, "different from the old" in text) == (422, True)
    assert change(NEW)[0] == 204

    assert console.client.get("/api/me", headers=ravi.headers).json()["must_change_password"] is False
    assert console.client.get("/api/platform/accounts", headers=ravi.headers).status_code == 200
    assert console.sign_in(created["email"], created["temporary_password"]).status_code == 400
    assert console.sign_in(created["email"], NEW).status_code == 200


def test_the_log_says_who_and_never_the_password(console: ConsoleForTests, admin: Person) -> None:
    created = create_account(console, admin)
    ravi = console.sign_in_with(created["email"], created["temporary_password"])
    console.client.post("/api/me/password", json={"password": NEW}, headers=ravi.headers)
    console.client.post(f"/api/platform/accounts/{ravi.id}/new-password", headers=admin.headers)
    with console.database.transaction("control_platform") as platform:
        rows = platform.execute(
            """SELECT actor_id, action, log::text, request_id FROM audit.audit_log AS log
               WHERE entity_id = %s ORDER BY id""",
            [str(ravi.id)],
        ).fetchall()
    assert [(row[0], row[1]) for row in rows] == [
        (str(admin.id), "user.created"),
        (str(ravi.id), "user.password_changed"),
        (str(admin.id), "user.password_replaced"),
    ]
    for row in rows:
        assert row[3] is not None  # joins the entry with the log lines of the same request
        assert created["temporary_password"] not in row[2]
        assert NEW not in row[2]
        assert created["email"] not in row[2]


def test_an_address_can_have_only_one_account(console: ConsoleForTests, admin: Person) -> None:
    created = create_account(console, admin)
    again = {"email": created["email"].upper(), "name": "Another"}
    refusal = console.client.post("/api/platform/accounts", json=again, headers=admin.headers)
    assert (refusal.status_code, refusal.json()["code"]) == (409, "conflict")
    # The first one's password still works.
    assert console.sign_in(created["email"], created["temporary_password"]).status_code == 200


def test_an_account_that_exists_only_at_the_login_service_is_taken_over(
    console: ConsoleForTests, admin: Person
) -> None:
    """Made by hand in the dashboard, or left over from a crash."""
    left_over = console.sign_in_directly(f"left-{uuid.uuid4().hex}@tomato.example")
    console.sign_in_directly(f"x{left_over.email}")  # the search at the login service finds this one too
    wish = {"email": left_over.email, "name": "Left"}
    created = console.client.post("/api/platform/accounts", json=wish, headers=admin.headers).json()
    assert created["person_id"] == str(left_over.id)
    assert console.sign_in(left_over.email, created["temporary_password"]).status_code == 200


@pytest.mark.parametrize(
    "wish",
    [
        {"email": "no-address", "name": "Ravi"},
        {"email": "two words@tomato.example", "name": "Ravi"},
        {"email": "ravi@tomato.example", "name": "  "},
        {"email": "ravi@tomato.example"},
        {},
    ],
)
def test_a_wish_with_a_mistake_names_the_field(console: ConsoleForTests, admin: Person, wish: dict[str, str]) -> None:
    refusal = console.client.post("/api/platform/accounts", json=wish, headers=admin.headers)
    assert (refusal.status_code, refusal.json()["code"]) == (422, "invalid")
    assert refusal.json()["field"] in ("email", "name")


def test_nobody_has_to_read_a_pattern(console: ConsoleForTests, admin: Person) -> None:
    wish = {"email": "ravi@tomato", "name": "Ravi"}
    refusal = console.client.post("/api/platform/accounts", json=wish, headers=admin.headers)
    assert refusal.json()["detail"] == "email: This is not in the right form"


def test_a_refused_password_is_not_repeated(console: ConsoleForTests, admin: Person) -> None:
    refusal = console.client.post("/api/me/password", json={"password": "secret-1"}, headers=admin.headers)
    assert refusal.status_code == 422
    assert "secret-1" not in refusal.text


# Forgotten passwords and disabled accounts


def test_a_forgotten_password_is_replaced(console: ConsoleForTests, admin: Person) -> None:
    created = create_account(console, admin)
    replaced = console.client.post(
        f"/api/platform/accounts/{created['person_id']}/new-password", headers=admin.headers
    ).json()
    assert replaced["temporary_password"] != created["temporary_password"]
    assert console.sign_in(created["email"], created["temporary_password"]).status_code == 400
    ravi = console.sign_in_with(created["email"], replaced["temporary_password"])
    assert console.client.get("/api/me", headers=ravi.headers).json()["must_change_password"] is True


def look(console: ConsoleForTests, session: dict[str, str]) -> int:
    headers = {"Authorization": f"Bearer {session['access_token']}"}
    return console.client.get("/api/me", headers=headers).status_code


def test_signing_out_ends_every_copy_of_the_session(console: ConsoleForTests, admin: Person) -> None:
    created = create_account(console, admin)
    here, elsewhere = (console.sign_in(created["email"], created["temporary_password"]).json() for _ in range(2))
    renewed = console.login.post(
        "/auth/v1/token?grant_type=refresh_token",
        json={"refresh_token": here["refresh_token"]},
        headers={"apikey": "pretend-publishable"},
    ).json()
    assert [look(console, session) for session in (here, renewed, elsewhere)] == [200, 200, 200]

    for _ in range(2):  # twice changes nothing and is no mistake
        headers = {"Authorization": f"Bearer {here['access_token']}"}
        assert console.client.post("/api/me/sign-out", headers=headers).status_code == 204
    # The login tokens themselves would still be good for an hour.
    assert [look(console, session) for session in (here, renewed, elsewhere)] == [401, 401, 200]
    person = uuid.UUID(created["person_id"])
    assert [entry for entry in console.read_log(None) if entry[0] == str(person)] == [(str(person), "user.signed_out")]


def test_a_new_password_ends_the_other_sessions(console: ConsoleForTests, admin: Person) -> None:
    created = create_account(console, admin)
    here, elsewhere = (console.sign_in(created["email"], created["temporary_password"]).json() for _ in range(2))
    time.sleep(1)  # a token knows its own time only to the second
    headers = {"Authorization": f"Bearer {here['access_token']}"}
    assert console.client.post("/api/me/password", json={"password": NEW}, headers=headers).status_code == 204
    assert [look(console, session) for session in (here, elsewhere)] == [200, 401]

    time.sleep(1)
    address = f"/api/platform/accounts/{created['person_id']}/new-password"
    assert console.client.post(address, headers=admin.headers).status_code == 200
    assert look(console, here) == 401


def test_a_disabled_account_opens_nothing_from_the_next_click_on(console: ConsoleForTests, admin: Person) -> None:
    person = console.add_person("ravi", PLATFORM, "Viewer")
    assert console.client.get("/api/platform/accounts", headers=person.headers).status_code == 200
    for _ in range(2):  # twice changes nothing and is no mistake
        answer = console.client.post(f"/api/platform/accounts/{person.id}/disable", headers=admin.headers)
        assert answer.status_code == 204
    for address in ("/api/me", "/api/platform/accounts"):
        refusal = console.client.get(address, headers=person.headers)
        assert (refusal.status_code, refusal.json()["code"]) == (403, "no_account")
    assert console.client.post(f"/api/platform/accounts/{person.id}/enable", headers=admin.headers).status_code == 204
    assert console.client.get("/api/me", headers=person.headers).status_code == 200
    with console.database.transaction("control_platform") as platform:
        actions = platform.execute(
            "SELECT action FROM audit.audit_log WHERE entity_id = %s ORDER BY id", [str(person.id)]
        ).fetchall()
    assert [row[0] for row in actions] == ["user.disabled", "user.enabled"]


def test_nobody_disables_themselves(console: ConsoleForTests, admin: Person) -> None:
    refusal = console.client.post(f"/api/platform/accounts/{admin.id}/disable", headers=admin.headers)
    assert (refusal.status_code, "your own" in refusal.json()["detail"]) == (409, True)


def test_the_only_admin_of_a_team_cannot_be_disabled(console: ConsoleForTests, admin: Person, team_a: Team) -> None:
    only = console.add_person("only", team_a.id, "Admin")
    # Another one who cannot sign in does not help.
    disabled = console.add_person("disabled", team_a.id, "Admin")
    assert (
        console.client.post(f"/api/platform/accounts/{disabled.id}/disable", headers=admin.headers).status_code == 204
    )
    refusal = console.client.post(f"/api/platform/accounts/{only.id}/disable", headers=admin.headers)
    assert refusal.status_code == 409
    assert "the only admin of" in refusal.json()["detail"]
    console.add_person("second", team_a.id, "Admin")
    assert console.client.post(f"/api/platform/accounts/{only.id}/disable", headers=admin.headers).status_code == 204


def test_nobody_manages_the_account_of_somebody_who_may_do_more(console: ConsoleForTests, admin: Person) -> None:
    """Whoever sets a password can sign in with it."""
    role = console.make_role(PLATFORM, "platform.settings.read", "platform.people.manage")
    helper = console.add_person("helper", PLATFORM, role)
    colleague = console.add_person("colleague", PLATFORM, role)
    for action in ("new-password", "disable", "enable"):
        refusal = console.client.post(f"/api/platform/accounts/{admin.id}/{action}", headers=helper.headers)
        assert (refusal.status_code, refusal.json()["code"]) == (403, "not_allowed"), action
    answer = console.client.post(f"/api/platform/accounts/{colleague.id}/disable", headers=helper.headers)
    assert answer.status_code == 204


def test_an_unknown_account_is_not_found(console: ConsoleForTests, admin: Person) -> None:
    for action in ("new-password", "disable", "enable"):
        answer = console.client.post(f"/api/platform/accounts/{uuid.uuid4()}/{action}", headers=admin.headers)
        assert answer.status_code == 404


def test_a_visitor_cannot_lock_out_the_next_one(console: ConsoleForTests, admin: Person) -> None:
    created = console.client.post(
        "/api/platform/accounts", json={"email": VISITOR, "name": "Visitor"}, headers=admin.headers
    ).json()
    prepared = console.sign_in_with(VISITOR, created["temporary_password"])
    change = {"password": NEW}  # whoever prepares the account chooses the password that stays
    assert console.client.post("/api/me/password", json=change, headers=prepared.headers).status_code == 204

    visitor = console.sign_in_with(VISITOR, NEW)
    another = {"password": "only-i-know-this-one"}
    refusal = console.client.post("/api/me/password", json=another, headers=visitor.headers)
    assert (refusal.status_code, "share this account" in refusal.json()["detail"]) == (403, True)
    assert console.sign_in(VISITOR, NEW).status_code == 200


def test_whoever_only_looks_sees_no_email_of_an_account(console: ConsoleForTests, admin: Person) -> None:
    viewer = console.add_person("olga", PLATFORM, "Viewer")
    assert {one["email"] for one in console.ask(viewer, "GET", "/api/platform/accounts")[1]} == {None}
    assert admin.email in {one["email"] for one in console.ask(admin, "GET", "/api/platform/accounts")[1]}
