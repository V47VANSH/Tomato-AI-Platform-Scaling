"""Groups of checks and policies, through the console's API: who may make them, and what other teams see of them."""

import uuid
from typing import Any

import pytest

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team
from .throwaway_server import Database

WORDS = {"kind": "words", "when_found": "hide", "values": ["Project Basil"]}


@pytest.fixture
def manager(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("mina", team_a.id, "Manager")


def make_group(console: ConsoleForTests, person: Person, team: uuid.UUID, name: str, *checks: object) -> str:
    form = {"name": name, "checks": list(checks) or [WORDS]}
    status, made = console.ask(person, "POST", f"/api/teams/{team}/guardrail-groups", form)
    assert status == 201, made
    return str(made["id"])


def read(console: ConsoleForTests, person: Person, team: uuid.UUID, page: str) -> list[dict[str, Any]]:
    """Without the group and the policy that every team of the tests has."""
    found = console.ask(person, "GET", f"/api/teams/{team}/{page}")[1]
    return [row for row in (found if page == "guardrail-groups" else found["own"]) if row["name"].lower() != "usual"]


def make_policy(console: ConsoleForTests, person: Person, team: uuid.UUID, group: str, **changes: object) -> int:
    form = {"name": "Basil", "group_id": group, "places": ["question", "answer"], **changes}
    return console.ask(person, "POST", f"/api/teams/{team}/policies", form)[0]


def test_a_group_in_use_stays(console: ConsoleForTests, team_a: Team, manager: Person) -> None:
    address = f"/api/teams/{team_a.id}"
    group = make_group(console, manager, team_a.id, "words")
    assert make_policy(console, manager, team_a.id, group) == 201
    assert make_policy(console, manager, team_a.id, group) == 409  # the same name again
    assert console.ask(manager, "DELETE", f"{address}/guardrail-groups/{group}")[0] == 409

    policy = read(console, manager, team_a.id, "policies")[0]
    assert (policy["group_name"], policy["kinds"], policy["places"]) == ("words", ["words"], ["question", "answer"])
    assert console.ask(manager, "DELETE", f"{address}/policies/{policy['id']}")[0] == 204
    assert console.ask(manager, "DELETE", f"{address}/guardrail-groups/{group}")[0] == 204
    assert read(console, manager, team_a.id, "guardrail-groups") == []


def test_another_team_reaches_nothing(console: ConsoleForTests, team_a: Team, team_b: Team, manager: Person) -> None:
    group = make_group(console, manager, team_a.id, "words")
    stranger = console.add_person("ravi", team_b.id, "Admin")
    assert read(console, stranger, team_b.id, "guardrail-groups") == []
    assert make_policy(console, stranger, team_b.id, group) == 404
    address = f"/api/teams/{team_b.id}/guardrail-groups/{group}"
    assert console.ask(stranger, "PUT", address, {"name": "mine", "checks": [WORDS]})[0] == 404
    assert console.ask(stranger, "DELETE", address)[0] == 404


def test_a_shared_group_can_be_used_but_not_read(
    console: ConsoleForTests, database: Database, team_a: Team, team_b: Team, manager: Person
) -> None:
    group = make_group(console, manager, team_a.id, "shared")
    owner = console.add_person("asha", team_a.id, "Admin")
    form = {"may": "use", "to_kind": "team", "to_team_id": str(team_b.id)}
    assert console.ask(owner, "POST", f"/api/teams/{team_a.id}/things/{group}/access", form)[0] == 201

    receiver = console.add_person("ravi", team_b.id, "Manager")
    seen = read(console, receiver, team_b.id, "guardrail-groups")
    assert [(found["name"].endswith("/shared"), found["checks"], found["kinds"]) for found in seen] == [
        (True, None, ["words"])
    ]
    assert make_policy(console, receiver, team_b.id, group) == 201
    # Taken back: the policy goes on, because switching a check off must never happen by accident.
    with database.connect("postgres") as administrator:
        administrator.execute("DELETE FROM control.grants WHERE thing_id = %s", [group])
    policy = read(console, receiver, team_b.id, "policies")[0]
    off = {"name": "Basil", "group_id": group, "places": ["question"], "is_on": False}
    assert console.ask(receiver, "PUT", f"/api/teams/{team_b.id}/policies/{policy['id']}", off)[0] == 204


def test_a_rule_for_the_company(console: ConsoleForTests, team_a: Team, team_b: Team, manager: Person) -> None:
    own_group = make_group(console, manager, team_a.id, "own")
    assert make_policy(console, manager, team_a.id, own_group, covers="all") == 403

    boss = console.add_person("boss", PLATFORM, "Admin")
    helper = console.add_person("helper", PLATFORM, "Manager")
    group = make_group(console, helper, PLATFORM, f"company-{uuid.uuid4().hex[:8]}")
    name = f"No Basil {group}"
    chosen = {"covers": "chosen", "chosen_teams": [str(team_a.id)], "name": name}
    assert make_policy(console, helper, PLATFORM, group, **chosen) == 403  # guardrails.edit is not enough
    assert make_policy(console, boss, PLATFORM, group, **chosen) == 201

    def seen_by(team: Team, person: Person) -> list[object]:
        found = console.ask(person, "GET", f"/api/teams/{team.id}/policies")[1]
        return [policy for policy in found["companys"] if policy["name"] == name]

    told = seen_by(team_a, manager)
    assert len(told) == 1 and "Basil" not in str(told).replace(name, "")
    assert seen_by(team_b, console.add_person("ravi", team_b.id, "Manager")) == []

    policy = next(
        found
        for found in console.ask(boss, "GET", f"/api/teams/{PLATFORM}/policies")[1]["own"]
        if found["name"] == name
    )
    for method, form in (("PUT", {"name": name, "group_id": group, "places": ["question"]}), ("DELETE", None)):
        assert console.ask(manager, method, f"/api/teams/{team_a.id}/policies/{policy['id']}", form)[0] == 404
        assert console.ask(helper, method, f"/api/teams/{PLATFORM}/policies/{policy['id']}", form)[0] == 403


def test_a_rule_for_chosen_teams_says_which(console: ConsoleForTests, team_a: Team) -> None:
    """A rule that was meant for two teams, and counts for none or for all, would be worse than an error."""
    boss = console.add_person("boss", PLATFORM, "Admin")
    group = make_group(console, boss, PLATFORM, f"company-{uuid.uuid4().hex[:8]}")
    policy = {"group_id": group, "places": ["question"]}
    limit = {"for_each": "team", "period": "day", "limit_requests": 1}
    for page, form in (("policies", policy), ("limits", limit), ("tool-rules", {"outcome": "ask"})):
        for covers, teams in (("chosen", []), ("all", [str(team_a.id)])):
            wish = {"name": f"One {uuid.uuid4().hex[:8]}", "covers": covers, "chosen_teams": teams, **form}
            status, answer = console.ask(boss, "POST", f"/api/teams/{PLATFORM}/{page}", wish)
            assert (status, "Choose the teams" in str(answer)) == (422, True), (page, covers)
