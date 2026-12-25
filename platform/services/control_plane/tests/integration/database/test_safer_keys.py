"""Keys that work only from some networks, that are renewed, and that follow the rules of the company."""

import uuid
from collections.abc import Iterator
from datetime import datetime

import pytest
from agent_runtime.agents.networks import works_from
from control_plane.repositories.snapshot import KEYS
from psycopg.errors import InsufficientPrivilege

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team
from .test_console_keys import wish
from .throwaway_server import Database

OPEN = {"application_days": None, "own_days": 90, "needs_owner": False}


@pytest.fixture
def admin(console: ConsoleForTests, team_a: Team) -> Person:
    person = console.add_person("admin", team_a.id, "Admin")
    route = {"route_id": str(team_a.route)}  # without one, no key of the team would reach a gateway
    assert console.ask(person, "PUT", f"/api/teams/{team_a.id}/default-route", route)[0] == 204
    return person


@pytest.fixture
def boss(console: ConsoleForTests) -> Iterator[Person]:
    """Whoever makes the rules of the company. Afterwards they are as before."""
    person = console.add_person("boss", PLATFORM, "Admin")
    yield person
    assert console.ask(person, "PUT", "/api/platform/key-rules", OPEN)[0] == 204


def networks_at_the_gateways(database: Database, key: uuid.UUID) -> object:
    with database.transaction("control_snapshot") as reader:
        cursor = reader.execute(KEYS.encode())
        assert cursor.description is not None
        place = [column.name for column in cursor.description].index("networks")
        return next(row[place] for row in cursor.fetchall() if row[0] == key)


def test_the_gateways_hear_from_where_a_key_works(
    console: ConsoleForTests, database: Database, team_a: Team, team_b: Team, admin: Person
) -> None:
    address = f"/api/teams/{team_a.id}/applications/{team_a.application}/networks"
    assert networks_at_the_gateways(database, team_a.key) == []
    for wrong in (
        "203.0.113.7/24",
        "office",
        "::ffff:203.0.113.0/120",
    ):  # the first one names one address and a network
        assert console.ask(admin, "PUT", address, {"networks": [wrong]})[0] == 422, wrong
    networks = [" 203.0.113.0/24", "198.51.100.7"]
    assert console.ask(admin, "PUT", address, {"networks": networks})[0] == 204
    assert networks_at_the_gateways(database, team_a.key) == ["203.0.113.0/24", "198.51.100.7/32"]
    stranger = console.add_person("ravi", team_b.id, "Admin")
    of_b = f"/api/teams/{team_b.id}/applications/{team_a.application}/networks"
    assert console.ask(stranger, "PUT", of_b, {"networks": []})[0] == 404


@pytest.mark.parametrize(
    ("address", "works"),
    [("203.0.113.7", True), ("::ffff:203.0.113.7", True), ("198.51.100.1", False), ("", False), ("unknown", False)],
)
def test_the_agent_runtime_checks_the_network_too(address: str, works: bool) -> None:  # noqa: FBT001
    assert works_from(["203.0.113.0/24", "2001:db8::/32"], address) == works
    assert works_from([], address)


def test_renewing_a_key(console: ConsoleForTests, team_a: Team, team_b: Team, admin: Person) -> None:
    base = f"/api/teams/{team_a.id}/keys"
    old = console.ask(admin, "POST", base, wish(team_a, rpm_limit=30, days=10, uses=["models", "tools"]))[1]
    status, new = console.ask(admin, "POST", f"{base}/{old['id']}/renewals", {"hours": 2})
    assert status == 201
    assert new["secret"] != old["secret"]
    # Both work for now.
    assert console.gateway_keys() >= {old["id"], new["id"]}
    keys = {key["id"]: key for key in console.ask(admin, "GET", base)[1]}
    left = datetime.fromisoformat(keys[old["id"]]["expires_at"]) - datetime.fromisoformat(keys[new["id"]]["created_at"])
    assert left.total_seconds() == pytest.approx(2 * 3600, abs=60)
    same = ("name", "role", "application", "environment", "uses", "rpm_limit")
    assert [keys[new["id"]][name] for name in same] == [keys[old["id"]][name] for name in same]
    life = datetime.fromisoformat(keys[new["id"]]["expires_at"]) - datetime.fromisoformat(keys[new["id"]]["created_at"])
    assert life.days in (9, 10)
    assert console.ask(admin, "POST", f"{base}/{old['id']}/renewals", {"hours": 2})[0] == 409  # once is enough
    stranger = console.add_person("ravi", team_b.id, "Admin")
    of_b = f"/api/teams/{team_b.id}/keys/{new['id']}/renewals"
    assert console.ask(stranger, "POST", of_b, {"hours": 2})[0] == 404


def test_zero_hours_stop_the_old_key_at_once(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    base = f"/api/teams/{team_a.id}/keys"
    old = console.ask(admin, "POST", base, wish(team_a))[1]
    new = console.ask(admin, "POST", f"{base}/{old['id']}/renewals", {"hours": 0})[1]
    assert console.gateway_keys() & {old["id"], new["id"]} == {new["id"]}


def test_nobody_makes_a_key_live_longer(database: Database, team_a: Team) -> None:
    """Also a mistake in our code could not."""
    end = "UPDATE control.api_keys SET expires_at = now() + make_interval(days => %s) WHERE id = %s"
    with database.transaction("control_app", team_a.id) as app:
        app.execute(end, [5, team_a.key])
    with pytest.raises(InsufficientPrivilege), database.transaction("control_app", team_a.id) as app:
        app.execute(end, [6, team_a.key])


def test_the_rules_of_the_company(console: ConsoleForTests, team_a: Team, admin: Person, boss: Person) -> None:
    keys, own = f"/api/teams/{team_a.id}/keys", f"/api/teams/{team_a.id}/own-keys"
    old = console.ask(admin, "POST", keys, wish(team_a))[1]  # without an end
    rules = {"application_days": 30, "own_days": 7, "needs_owner": True}
    assert console.ask(admin, "PUT", "/api/platform/key-rules", rules)[0] == 404
    assert console.ask(boss, "PUT", "/api/platform/key-rules", rules)[0] == 204
    assert console.ask(admin, "GET", f"/api/teams/{team_a.id}/key-rules")[1] == rules

    assert console.ask(admin, "POST", keys, wish(team_a, days=30))[0] == 409  # nobody answers for it
    about = {
        "description": "",
        "owner_id": str(admin.id),
        "is_disabled": False,
        "is_limited": False,
        "data_level": None,
    }
    application = f"/api/teams/{team_a.id}/applications/{team_a.application}"
    assert console.ask(admin, "PUT", application, about)[0] == 204
    assert console.ask(admin, "POST", keys, wish(team_a, days=30))[0] == 201
    assert console.ask(admin, "POST", keys, wish(team_a, days=31))[0] == 422
    assert console.ask(admin, "POST", keys, wish(team_a))[0] == 422
    assert console.ask(admin, "POST", own, {"name": "laptop", "days": 8})[0] == 422
    assert console.ask(admin, "POST", own, {"name": "laptop", "days": 7})[0] == 201

    # A key from before the rule gets the longest life that is allowed today.
    new = console.ask(admin, "POST", f"{keys}/{old['id']}/renewals", {"hours": 1})[1]
    found = next(key for key in console.ask(admin, "GET", keys)[1] if key["id"] == new["id"])
    assert (datetime.fromisoformat(found["expires_at"]) - datetime.fromisoformat(found["created_at"])).days in (29, 30)
