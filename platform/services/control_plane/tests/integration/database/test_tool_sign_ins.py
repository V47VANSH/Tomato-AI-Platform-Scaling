"""Everybody signs in at a tool server with their own account, and nobody ever gets the sign-in of somebody else."""

import uuid
from typing import Any

import pytest
from control_plane.domain.tools import SignInStep

from .console import ConsoleForTests, Person
from .teams import Team
from .test_tool_servers import URL, find, of


@pytest.fixture
def admin(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("ann", team_a.id, "Admin")


@pytest.fixture
def server(console: ConsoleForTests, admin: Person, team_a: Team) -> str:
    form = {"name": f"mail-{uuid.uuid4().hex[:8]}", "url": URL, "sign_in": "person"}
    status, made = console.ask(admin, "POST", of(team_a), form)
    assert status == 201, made
    return str(made["id"])


def begin(console: ConsoleForTests, person: Person, team: Team, server: str) -> str:
    """Return the text that comes back with the person."""
    status, answer = console.ask(person, "POST", f"{of(team)}/{server}/sign-in")
    assert status == 200, answer
    return str(answer["address"].partition("state=")[2])


def come_back(console: ConsoleForTests, person: Person, team: Team, state: str, code: str) -> tuple[int, Any]:
    return console.ask(person, "POST", f"/api/teams/{team.id}/tool-sign-ins", {"state": state, "code": code})


def ask_as_gateway(console: ConsoleForTests, server: str, person: Person) -> SignInStep:
    assert console.sign_ins is not None and console.client.portal is not None
    return console.client.portal.call(console.sign_ins.find_for_gateway, uuid.UUID(server), person.id)


def test_two_people_use_the_same_server_each_under_their_own_name(
    console: ConsoleForTests, admin: Person, team_a: Team, server: str
) -> None:
    ravi = console.add_person("ravi", team_a.id, "Viewer")
    for person, name in ((admin, "ann"), (ravi, "ravi")):
        assert ask_as_gateway(console, server, person).sealed == ""
        state = begin(console, person, team_a, server)
        assert come_back(console, person, team_a, state, name) == (200, {"server_id": server})
        assert come_back(console, person, team_a, state, name)[0] == 409  # only once
    assert ask_as_gateway(console, server, admin).sealed == "token for ann"
    assert ask_as_gateway(console, server, ravi).sealed == "token for ravi"

    assert console.ask(ravi, "DELETE", f"{of(team_a)}/{server}/sign-in")[0] == 204
    assert ask_as_gateway(console, server, ravi).sealed == ""
    assert not find(console, ravi, team_a, server)["is_signed_in"]
    assert find(console, admin, team_a, server)["is_signed_in"]


def test_nobody_finishes_what_somebody_else_began(
    console: ConsoleForTests, admin: Person, team_a: Team, team_b: Team, server: str
) -> None:
    """Otherwise I could send you a link, you sign in, and I work with your account."""
    ravi = console.add_person("ravi", team_a.id, "Admin")
    state = begin(console, admin, team_a, server)
    assert come_back(console, ravi, team_a, state, "ravi")[0] == 409
    assert come_back(console, admin, team_a, state, "wrong")[0] == 409
    stranger = console.add_person("mina", team_b.id, "Admin")
    assert console.ask(stranger, "POST", f"{of(team_b)}/{server}/sign-in")[0] == 404
    assert come_back(console, admin, team_a, state, "ann")[0] == 200  # the others have not used it up


def test_a_sign_in_is_renewed_shortly_before_it_ends(
    console: ConsoleForTests, admin: Person, team_a: Team, server: str
) -> None:
    come_back(console, admin, team_a, begin(console, admin, team_a, server), "short")
    assert [ask_as_gateway(console, server, admin).sealed for _ in range(2)] == ["renewed", "renewed"]
    assert console.tool_gateway.renewed == 1

    come_back(console, admin, team_a, begin(console, admin, team_a, server), "short")
    console.tool_gateway.is_over = True
    assert ask_as_gateway(console, server, admin).sealed == ""
    assert not find(console, admin, team_a, server)["is_signed_in"]


def test_we_look_with_the_account_of_whoever_looks(
    console: ConsoleForTests, admin: Person, team_a: Team, server: str
) -> None:
    look = f"{of(team_a)}/{server}/look"
    status, answer = console.ask(admin, "POST", look)
    assert (status, answer["detail"][:26]) == (409, "Everybody signs in there t")
    come_back(console, admin, team_a, begin(console, admin, team_a, server), "ann")
    assert console.ask(admin, "POST", look)[0] == 200
