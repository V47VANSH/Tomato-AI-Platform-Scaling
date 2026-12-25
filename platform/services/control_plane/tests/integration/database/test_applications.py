"""Applications, through the console's API and in the settings of the gateways."""

import uuid
from typing import Any

import pytest
from control_plane.domain.permissions import Permission
from control_plane.repositories.snapshot import KEYS

from .console import ConsoleForTests, Person
from .teams import Team
from .throwaway_server import Database


@pytest.fixture
def admin(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("admin", team_a.id, "Admin")


def read_keys(console: ConsoleForTests, admin: Person, team: Team) -> dict[str, bool]:
    keys = console.ask(admin, "GET", f"/api/teams/{team.id}/keys")[1]
    return {key["id"]: key["works"] for key in keys}


def test_switching_an_application_off_stops_all_its_keys(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    # Without a default route, no key of the team would reach a gateway.
    route = {"route_id": str(team_a.route)}
    assert console.ask(admin, "PUT", f"/api/teams/{team_a.id}/default-route", route)[0] == 204
    base = f"/api/teams/{team_a.id}/applications"
    status, made = console.ask(admin, "POST", base, {"name": "refund-agent", "owner_id": str(admin.id)})
    assert status == 201
    form = {"environment": "production", "role_id": str(team_a.role), "application_id": made["id"]}
    keys = [console.ask(admin, "POST", f"/api/teams/{team_a.id}/keys", {"name": name, **form})[1] for name in "ab"]

    def switch(*, is_disabled: bool) -> int:
        change = {
            "description": "Decides refunds",
            "owner_id": str(admin.id),
            "is_disabled": is_disabled,
            "is_limited": False,
            "data_level": None,
        }
        return console.ask(admin, "PUT", f"{base}/{made['id']}", change)[0]

    assert switch(is_disabled=True) == 204
    works = read_keys(console, admin, team_a)
    assert [works[key["id"]] for key in keys] == [False, False]
    assert works[str(team_a.key)]  # of another application
    assert console.gateway_keys() & {key["id"] for key in keys} == set()

    assert switch(is_disabled=False) == 204
    assert console.gateway_keys() >= {key["id"] for key in keys}
    application = next(one for one in console.ask(admin, "GET", base)[1] if one["id"] == made["id"])
    assert (application["owner"], application["keys"], application["description"]) == ("Admin", 2, "Decides refunds")


def test_the_least_level_of_an_application(
    console: ConsoleForTests, database: Database, team_a: Team, admin: Person
) -> None:
    assert console.ask(admin, "PUT", f"/api/teams/{team_a.id}/default-route", {"route_id": str(team_a.route)})[0] == 204
    form = {
        "name": "Key keeper",
        "permissions": [Permission.APPLICATION_KEYS_MANAGE],
    }
    role = console.ask(admin, "POST", f"/api/teams/{team_a.id}/roles", form)[1]["id"]
    keeper = console.add_person("keeper", team_a.id, uuid.UUID(role))
    address = f"/api/teams/{team_a.id}/applications/{team_a.application}"

    def set_level(person: Person, level: str | None) -> int:
        change = {"description": "", "owner_id": None, "is_disabled": False, "is_limited": False, "data_level": level}
        return console.ask(person, "PUT", address, change)[0]

    # More sensitive: whoever manages applications can say so. Less sensitive: only who decides about access.
    assert [set_level(keeper, level) for level in ("public", "internal", "confidential", None)] == [403, 204, 204, 403]
    with database.transaction("control_snapshot") as snapshot:
        rows = snapshot.execute(KEYS.encode()).fetchall()
    assert "confidential" in {value for row in rows if row[0] == team_a.key for value in row if isinstance(value, str)}
    assert set_level(admin, None) == 204


def test_a_name_is_taken_only_once_in_a_team(console: ConsoleForTests, team_a: Team, team_b: Team) -> None:
    for team in (team_a, team_b):
        person = console.add_person("admin", team.id, "Admin")
        base = f"/api/teams/{team.id}/applications"
        assert console.ask(person, "POST", base, {"name": "menu-helper"})[0] == 201
        status, refusal = console.ask(person, "POST", base, {"name": "menu-helper"})
        assert (status, "already" in refusal["detail"]) == (409, True)


def test_only_somebody_from_the_team_answers_for_it(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    stranger = console.add_person("ravi")
    wish: dict[str, Any] = {"name": "chat-bot", "owner_id": str(stranger.id)}
    assert console.ask(admin, "POST", f"/api/teams/{team_a.id}/applications", wish)[0] == 422

    # Whoever leaves the team answers for nothing any more.
    leaver = console.add_person("mina", team_a.id, "Developer")
    made = console.ask(admin, "POST", f"/api/teams/{team_a.id}/applications", wish | {"owner_id": str(leaver.id)})[1]
    assert console.ask(admin, "DELETE", f"/api/teams/{team_a.id}/members/{leaver.id}")[0] == 204
    listed = console.ask(admin, "GET", f"/api/teams/{team_a.id}/applications")[1]
    assert next(one["owner"] for one in listed if one["id"] == made["id"]) is None


def test_another_team_can_neither_see_nor_use_nor_change_it(
    console: ConsoleForTests, team_a: Team, team_b: Team
) -> None:
    ravi = console.add_person("ravi", team_b.id, "Admin")
    base = f"/api/teams/{team_b.id}"
    assert str(team_a.application) not in {one["id"] for one in console.ask(ravi, "GET", f"{base}/applications")[1]}
    form = {"description": "", "owner_id": None, "is_disabled": True, "is_limited": False, "data_level": None}
    assert console.ask(ravi, "PUT", f"{base}/applications/{team_a.application}", form)[0] == 404
    key = {"name": "x", "environment": "staging", "role_id": str(team_b.role)}
    for application in (team_a.application, uuid.uuid4()):
        assert console.ask(ravi, "POST", f"{base}/keys", key | {"application_id": str(application)})[0] == 404
