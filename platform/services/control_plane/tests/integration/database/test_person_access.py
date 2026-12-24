"""The door of the console's API. A few invented addresses behind it show whom it lets in, and as whom."""

import uuid
from collections.abc import Iterator
from typing import Annotated

import pytest
from control_plane.api.person_access import PersonAccess
from control_plane.api.problems import add_problem_answers
from control_plane.clients.login_service import LoginService
from control_plane.database.connection import connect
from control_plane.domain.permissions import Permission
from control_plane.services.login import Login
from control_plane.services.visit import Visit
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import text
from tomato_common.web import create_app

from .console import LOGIN_ADDRESS, PLATFORM, ConsoleForTests, Person
from .teams import Team
from .throwaway_server import Database, make_settings

SEES = {
    "user": "SELECT current_user",
    "teams": "SELECT count(DISTINCT team_id) FROM control.team_members",
    "person": "SELECT control.current_person()",
}


@pytest.fixture(scope="module")
def client(console: ConsoleForTests, database: Database) -> Iterator[TestClient]:
    app = create_app("a few addresses")
    add_problem_answers(app)
    connections = connect(make_settings(database))
    http = AsyncClient(transport=ASGITransport(app=console.login.app), base_url=LOGIN_ADDRESS)
    login = Login(LoginService(http, "pretend-secret"), f"{LOGIN_ADDRESS}/auth/v1")
    add_addresses(app, PersonAccess(connections, login), database)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
        assert client.portal is not None
        client.portal.call(connections.close)


def add_addresses(app: FastAPI, access: PersonAccess, database: Database) -> None:
    async def describe(visit: Visit) -> dict[str, str]:
        found = {name: str((await visit.connection.execute(text(query))).scalar_one()) for name, query in SEES.items()}
        return {**found, "team": str(visit.team_id), "rights": " ".join(sorted(visit.access.permissions))}

    @app.get("/members/{team_id}")
    async def for_members(visit: Annotated[Visit, access.in_team(None)]) -> dict[str, str]:
        return await describe(visit)

    @app.get("/budgets/{team_id}")
    async def with_a_right(visit: Annotated[Visit, access.in_team(Permission.BUDGETS_EDIT)]) -> dict[str, str]:
        return await describe(visit)

    @app.get("/look/{team_id}")
    async def also_for_the_platform(
        visit: Annotated[Visit, access.in_team(Permission.USAGE_READ, Permission.PLATFORM_USAGE_READ)],
    ) -> dict[str, str]:
        return await describe(visit)

    @app.get("/platform")
    async def for_the_platform(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_TEAMS_MANAGE)],
    ) -> dict[str, str]:
        return await describe(visit)

    @app.post("/rename/{team_id}")
    async def rename(visit: Annotated[Visit, access.in_team(None)], name: str, way: str) -> str:
        await visit.connection.execute(text("UPDATE control.teams SET name = :name"), {"name": name})
        if way == "a mistake of ours":
            raise ZeroDivisionError("a secret detail")
        if way == "an impossible change":
            await visit.connection.execute(text("UPDATE control.teams SET name = NULL"))
        if way == "the connection breaks":
            number = (await visit.connection.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            with database.connect("postgres") as administrator:
                administrator.execute("SELECT pg_terminate_backend(%s)", [number])
        return "done"

    @app.post("/leave/{team_id}")
    async def leave(visit: Annotated[Visit, access.in_team(None)]) -> str:
        await visit.connection.execute(
            text("DELETE FROM control.team_members WHERE user_id = :id"), {"id": visit.person.id}
        )
        return "done"


def ask(client: TestClient, address: str, person: Person) -> tuple[int, dict[str, str]]:
    answer = client.get(address, headers=person.headers)
    return answer.status_code, answer.json()


# In a team


def test_a_member_enters_with_the_rights_of_their_role(
    client: TestClient, console: ConsoleForTests, team_a: Team
) -> None:
    manager = console.add_person("mina", team_a.id, "Manager")
    status, seen = ask(client, f"/budgets/{team_a.id}", manager)
    assert status == 200
    assert (seen["user"], seen["teams"]) == ("control_app", "1")  # the user that sees one team at a time
    assert (seen["person"], seen["team"]) == (str(manager.id), str(team_a.id))
    assert "budgets.edit" in seen["rights"]
    assert "members.manage" not in seen["rights"]


def test_without_the_right_the_answer_names_it(client: TestClient, console: ConsoleForTests, team_a: Team) -> None:
    viewer = console.add_person("vera", team_a.id, "Viewer")
    assert ask(client, f"/members/{team_a.id}", viewer)[0] == 200
    status, refusal = ask(client, f"/budgets/{team_a.id}", viewer)
    assert (status, refusal["code"]) == (403, "not_allowed")
    assert '"budgets.edit"' in refusal["detail"]


@pytest.mark.parametrize("address", ["members", "budgets", "look"])
def test_another_team_looks_like_one_that_does_not_exist(
    client: TestClient, console: ConsoleForTests, team_a: Team, team_b: Team, address: str
) -> None:
    admin = console.add_person("ann", team_a.id, "Admin")
    others = ask(client, f"/{address}/{team_b.id}", admin)
    nobodys = ask(client, f"/{address}/{uuid.uuid4()}", admin)
    assert others == nobodys
    assert (others[0], others[1]["code"]) == (404, "not_found")


def test_a_custom_role_counts_exactly(
    client: TestClient, console: ConsoleForTests, database: Database, team_a: Team
) -> None:
    """The role "Tester" of the test team allows only usage.read."""
    person = console.add_person("tess", team_a.id, team_a.role)
    assert ask(client, f"/look/{team_a.id}", person)[1]["rights"] == "usage.read"
    assert ask(client, f"/budgets/{team_a.id}", person)[0] == 403


def test_a_role_that_changes_counts_at_the_next_click(
    client: TestClient, console: ConsoleForTests, database: Database, team_a: Team
) -> None:
    person = console.add_person("mina", team_a.id, "Manager")
    assert ask(client, f"/budgets/{team_a.id}", person)[0] == 200
    with database.transaction("control_app", team_a.id) as app:
        app.execute("UPDATE control.team_members SET role_id = %s WHERE user_id = %s", [team_a.role, person.id])
    assert ask(client, f"/budgets/{team_a.id}", person)[0] == 403
    with database.transaction("control_app", team_a.id) as app:
        app.execute("DELETE FROM control.team_members WHERE user_id = %s", [person.id])
    assert ask(client, f"/budgets/{team_a.id}", person)[0] == 404


def test_a_disabled_team_is_gone(
    client: TestClient, console: ConsoleForTests, database: Database, team_a: Team
) -> None:
    person = console.add_person("ann", team_a.id, "Admin")
    with database.transaction("control_platform") as platform:
        platform.execute("UPDATE control.teams SET status = 'disabled' WHERE id = %s", [team_a.id])
    assert ask(client, f"/members/{team_a.id}", person)[0] == 404


# The Platform team


def test_the_platform_team_looks_at_every_team_without_a_right_in_it(
    client: TestClient, console: ConsoleForTests, team_a: Team
) -> None:
    auditor = console.add_person("olga", PLATFORM, "Viewer")
    status, seen = ask(client, f"/look/{team_a.id}", auditor)
    assert (status, seen["user"], seen["team"], seen["rights"]) == (200, "control_platform", str(team_a.id), "")
    # Only where the address says so.
    assert ask(client, f"/members/{team_a.id}", auditor)[0] == 404
    assert ask(client, f"/look/{uuid.uuid4()}", auditor)[0] == 404
    # And only with the right to look.
    helper = console.add_person("hans", PLATFORM, console.make_role(PLATFORM, "platform.people.manage"))
    assert ask(client, f"/look/{team_a.id}", helper)[0] == 404


def test_a_member_who_is_also_in_the_platform_team_enters_as_a_member(
    client: TestClient, console: ConsoleForTests, team_a: Team
) -> None:
    both = console.add_person("bo", team_a.id, "Viewer")
    console.add_member(PLATFORM, both, "Admin")
    assert ask(client, f"/look/{team_a.id}", both)[1]["user"] == "control_app"
    # To run the platform gives no right inside a team.
    assert ask(client, f"/budgets/{team_a.id}", both)[0] == 403


def test_only_the_platform_team_opens_its_pages(client: TestClient, console: ConsoleForTests, team_a: Team) -> None:
    status, seen = ask(client, "/platform", console.add_person("pia", PLATFORM, "Admin"))
    assert (status, seen["user"], seen["team"]) == (200, "control_platform", str(PLATFORM))
    assert ask(client, "/platform", console.add_person("olga", PLATFORM, "Manager"))[0] == 403
    status, refusal = ask(client, "/platform", console.add_person("ann", team_a.id, "Admin"))
    assert (status, refusal["code"]) == (404, "not_found")


# Saved, or an error


def read_name(database: Database, team: Team) -> str:
    with database.transaction("control_platform") as platform:
        row = platform.execute("SELECT name FROM control.teams WHERE id = %s", [team.id]).fetchone()
    assert row is not None
    return str(row[0])


@pytest.mark.parametrize("way", ["a mistake of ours", "an impossible change", "the connection breaks"])
def test_what_was_not_saved_is_never_called_done(
    client: TestClient, console: ConsoleForTests, database: Database, team_a: Team, way: str
) -> None:
    """The last way is the important one: the address itself has ended well, and only saving fails."""
    person = console.add_person("ann", team_a.id, "Admin")
    before = read_name(database, team_a)

    def rename(way: str) -> tuple[int, str]:
        answer = client.post(f"/rename/{team_a.id}", params={"name": "new", "way": way}, headers=person.headers)
        return answer.status_code, answer.text

    status, body = rename(way)
    assert status == 500
    assert "secret" not in body
    assert "UPDATE" not in body
    assert read_name(database, team_a) == before

    assert rename("a good one") == (200, '"done"')
    assert read_name(database, team_a) == "new"


def test_a_refusal_of_the_database_becomes_a_sentence(
    client: TestClient, console: ConsoleForTests, team_a: Team
) -> None:
    """Our code asks before the database does. This is for two people who do something at the same moment."""
    only = console.add_person("only", team_a.id, "Admin")
    refusal = client.post(f"/leave/{team_a.id}", headers=only.headers)
    assert (refusal.status_code, refusal.json()["code"]) == (409, "conflict")
    assert "at least one admin" in refusal.json()["detail"]
