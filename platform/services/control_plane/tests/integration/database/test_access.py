"""Who may use what: in the console, and in the settings of the gateways (docs/decisions/0041)."""

import asyncio
import json
import uuid
from dataclasses import dataclass
from typing import Any

import pytest
from control_plane.database.connection import connect
from control_plane.services.gateway_settings import GatewaySettings

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team, insert, insert_key
from .throwaway_server import Database, make_settings

ALLOWED, REFUSED, UNKNOWN = "allowed", "refused", "unknown"


@dataclass
class Account:
    """A provider account with two models that every team can use, as it is after an installation."""

    id: str
    name: str
    large: str
    small: str


@pytest.fixture
def account(database: Database) -> Account:
    name = f"acc-{uuid.uuid4().hex[:8]}"
    with database.transaction("control_platform") as platform:
        add = """INSERT INTO control.providers (name, kind, base_url)
                 VALUES (%s, 'openai_format', 'https://x') RETURNING id"""
        provider = insert(platform, add, name)
        models = []
        for size in ("large", "small"):
            add = """INSERT INTO control.models (provider_id, alias, upstream_name, context_window)
                     VALUES (%s, %s, 'x', 1000) RETURNING id"""
            models.append(insert(platform, add, provider, f"{name}-{size}"))
            platform.execute(
                "INSERT INTO control.model_prices VALUES (default, %s, 1, 1, 90, 'https://x', now())", [models[-1]]
            )
    return Account(str(provider), name, str(models[0]), str(models[1]))


@pytest.fixture
def owner(console: ConsoleForTests) -> Person:
    """An admin of the Platform team, which owns the accounts."""
    return console.add_person("boss", PLATFORM, "Admin")


@pytest.fixture
def admin(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("asha", team_a.id, "Admin")


class Lists:
    """Changes access lists the way the console does."""

    def __init__(self, console: ConsoleForTests) -> None:
        self.console = console

    def read(self, who: Person, team: uuid.UUID, thing: str) -> tuple[int, Any]:
        return self.console.ask(who, "GET", f"/api/teams/{team}/things/{thing}/access")

    def give(self, who: Person, team: uuid.UUID, thing: str, to_kind: str, **form: object) -> tuple[int, Any]:
        address = f"/api/teams/{team}/things/{thing}/access"
        return self.console.ask(who, "POST", address, {"to_kind": to_kind, **form})

    def take_back(self, who: Person, team: uuid.UUID, thing: str, to_kind: str) -> int:
        grants = self.read(who, team, thing)[1]["grants"]
        grant = next(one["id"] for one in grants if one["to_kind"] == to_kind)
        return self.console.ask(who, "DELETE", f"/api/teams/{team}/things/{thing}/access/{grant}")[0]

    def keep(self, who: Person, team: uuid.UUID, thing: str, *, is_kept: bool = True, is_listed: bool = False) -> int:
        switches = {"is_kept": is_kept, "is_listed": is_listed}
        return self.console.ask(who, "PUT", f"/api/teams/{team}/things/{thing}/access", switches)[0]


@pytest.fixture
def lists(console: ConsoleForTests) -> Lists:
    return Lists(console)


class Gateway:
    """What a gateway knows at one moment."""

    def __init__(self, database: Database) -> None:
        async def read() -> bytes:
            connections = connect(make_settings(database))
            try:
                return (await GatewaySettings(connections.snapshot).get_newest()).document
            finally:
                await connections.close()

        self.settings: dict[str, Any] = json.loads(asyncio.run(read()))

    def answers(self, name: str, *, key: uuid.UUID | None = None, person: Person | None = None) -> str:
        """What a caller hears who writes this name."""
        if key is not None:
            row = next(one for one in self.settings["keys"] if one["id"] == str(key))
        else:
            assert person is not None
            row = next(one for one in self.settings["members"] if one["person_id"] == str(person.id))
        things = next(one["things"] for one in self.settings["access"] if one["id"] == row["access"])
        found = [thing for thing in things if thing["name"] == name]
        assert len(found) <= 1
        if found:
            return ALLOWED if found[0]["is_allowed"] else REFUSED
        return ALLOWED if name in {thing["name"] for thing in self.settings["everyone"]} else UNKNOWN


@pytest.fixture(autouse=True)
def default_route(database: Database) -> None:
    """Without one, no team is in the settings of the gateways."""
    with database.transaction("control_platform") as platform:
        platform.execute(
            "INSERT INTO control.routes (name, strategy) VALUES ('default', 'cheapest') ON CONFLICT DO NOTHING"
        )


def names(answer: tuple[int, Any]) -> set[str]:
    assert answer[0] == 200
    return {one["name"] for one in answer[1]}


def test_an_owner_gives_a_box_to_one_team_only(
    console: ConsoleForTests,
    lists: Lists,
    database: Database,
    account: Account,
    owner: Person,
    team_a: Team,
    team_b: Team,
) -> None:
    people = {team.id: console.add_person("dev", team.id, "Developer") for team in (team_a, team_b)}
    large = f"{account.name}-large"
    assert Gateway(database).answers(large, person=people[team_b.id]) == ALLOWED  # as it always was

    assert lists.take_back(owner, PLATFORM, account.id, "everyone") == 204
    assert lists.give(owner, PLATFORM, account.id, "team", to_team_id=str(team_a.id))[0] == 201

    gateway = Gateway(database)
    assert gateway.answers(large, person=people[team_a.id]) == ALLOWED
    assert gateway.answers(large, person=people[team_b.id]) == UNKNOWN  # not even that it exists
    for team, is_there in ((team_a, True), (team_b, False)):
        person, base = people[team.id], f"/api/teams/{team.id}"
        assert (large in names(console.ask(person, "GET", f"{base}/models"))) == is_there
        assert (large in names(console.ask(person, "GET", f"{base}/things"))) == is_there
        assert lists.read(person, team.id, account.large)[0] == (200 if is_there else 404)
        manager = console.add_person("mina", team.id, "Manager")
        route = {"name": "big", "strategy": "cheapest", "targets": [{"model_id": account.large}]}
        assert console.ask(manager, "POST", f"{base}/routes", route)[0] == (201 if is_there else 422)


def test_a_route_loses_a_model_that_its_team_loses(
    console: ConsoleForTests,
    lists: Lists,
    database: Database,
    account: Account,
    owner: Person,
    team_a: Team,
    admin: Person,
) -> None:
    targets = [{"model_id": account.large}, {"model_id": account.small}]
    wish = {"name": "both", "strategy": "cheapest", "targets": targets}
    route = console.ask(admin, "POST", f"/api/teams/{team_a.id}/routes", wish)[1]["id"]
    copies = {"model_id": account.large, "percent": 5}
    trial = {"name": "tries", "strategy": "cheapest", "targets": targets[1:], "shadow": copies}
    with_copies = console.ask(admin, "POST", f"/api/teams/{team_a.id}/routes", trial)[1]["id"]
    before = next(one for one in Gateway(database).settings["routes"] if one["id"] == with_copies)
    assert before["shadow"] == {"model": f"{account.name}-large", "percent": 5, "ends_at": None}
    lists.take_back(owner, PLATFORM, account.id, "everyone")
    # The small one again, and only for a day.
    lists.give(owner, PLATFORM, account.small, "team", to_team_id=str(team_a.id), ends_at="2099-01-01T00:00:00Z")

    found = next(one for one in Gateway(database).settings["routes"] if one["id"] == route)
    assert [(one["model"], one["ends_at"]) for one in found["targets"]] == [
        (f"{account.name}-small", "2099-01-01T00:00:00+00:00")
    ]
    after = next(one for one in Gateway(database).settings["routes"] if one["id"] == with_copies)
    assert after["shadow"] is None


def test_a_team_keeps_a_model_for_some_of_its_people(
    console: ConsoleForTests,
    lists: Lists,
    database: Database,
    account: Account,
    team_a: Team,
    team_b: Team,
    admin: Person,
) -> None:
    developer, manager = (console.add_person(role.lower(), team_a.id, role) for role in ("Developer", "Manager"))
    neighbour = console.add_person("ravi", team_b.id, "Developer")
    large = f"{account.name}-large"
    assert lists.keep(admin, team_a.id, account.large) == 204
    role = str(console.find_role(team_a.id, "Manager"))
    assert lists.give(admin, team_a.id, account.large, "role", to_id=role)[0] == 201

    gateway = Gateway(database)
    assert gateway.answers(large, person=manager) == ALLOWED
    assert gateway.answers(large, person=developer) == REFUSED  # it is no secret inside the team
    assert gateway.answers(large, key=team_a.key) == REFUSED
    assert gateway.answers(f"{account.name}-small", person=developer) == ALLOWED
    assert gateway.answers(large, person=neighbour) == ALLOWED  # what one team keeps does not concern another

    def has(person: Person) -> bool:
        things = console.ask(person, "GET", f"/api/teams/{team_a.id}/things")[1]
        return bool(next(one["is_mine"] for one in things if one["id"] == account.large))

    assert (has(manager), has(developer)) == (True, False)

    # Taking the last one back does not open it: then nobody has it.
    assert lists.take_back(admin, team_a.id, account.large, "role") == 204
    assert (has(manager), has(developer)) == (False, False)
    assert lists.keep(admin, team_a.id, account.large, is_kept=False) == 204
    assert (has(manager), has(developer)) == (True, True)


def test_a_team_decides_only_about_itself(
    console: ConsoleForTests, lists: Lists, account: Account, team_a: Team, team_b: Team, admin: Person
) -> None:
    """The model belongs to the Platform team."""
    for form in ({"to_kind": "team", "to_team_id": str(team_b.id)}, {"to_kind": "everyone"}):
        assert console.ask(admin, "POST", f"/api/teams/{team_a.id}/things/{account.large}/access", form)[0] == 403
    assert lists.keep(admin, team_a.id, account.large, is_kept=False, is_listed=True) == 403
    given = lists.read(admin, team_a.id, account.id)[1]["grants"]
    assert [(one["to_kind"], one["is_ours"], one["is_from_owner"]) for one in given] == [("everyone", False, True)]
    address = f"/api/teams/{team_a.id}/things/{account.id}/access/{given[0]['id']}"
    assert console.ask(admin, "DELETE", address)[0] == 403

    # Nobody but an admin decides at all.
    for role in ("Viewer", "Developer", "Manager"):
        person = console.add_person(role.lower(), team_a.id, role)
        assert lists.keep(person, team_a.id, account.large) == 403
        assert lists.give(person, team_a.id, account.large, "person", to_id=str(person.id))[0] == 403


def test_a_route_that_is_shared_with_another_team(
    console: ConsoleForTests, lists: Lists, database: Database, team_a: Team, team_b: Team, admin: Person
) -> None:
    route, ravi = str(team_a.route), console.add_person("ravi", team_b.id, "Admin")
    slug = next(
        team["slug"]
        for team in console.ask(ravi, "GET", f"/api/teams/{team_b.id}/other-teams")[1]
        if team["id"] == str(team_a.id)
    )
    assert Gateway(database).answers(f"{slug}/chat", person=ravi) == UNKNOWN
    assert lists.read(ravi, team_b.id, route)[0] == 404

    assert lists.give(admin, team_a.id, route, "team", to_team_id=str(team_b.id))[0] == 201
    gateway = Gateway(database)
    assert gateway.answers(f"{slug}/chat", person=ravi) == ALLOWED
    assert gateway.answers("chat", person=ravi) == ALLOWED  # their own, which has the same name
    listed = console.ask(ravi, "GET", f"/api/teams/{team_b.id}/routes")[1]
    shared = next(one for one in listed if one["id"] == route)
    assert (shared["name"], shared["targets"], shared["is_shared"]) == (f"{slug}/chat", [], False)
    default = f"/api/teams/{team_b.id}/default-route"
    assert console.ask(ravi, "PUT", default, {"route_id": route})[0] == 204
    assert console.ask(ravi, "PUT", default, {"route_id": None})[0] == 204
    # To use it is not to own it.
    assert console.ask(ravi, "DELETE", f"/api/teams/{team_b.id}/routes/{route}")[0] == 404
    assert lists.give(ravi, team_b.id, route, "everyone")[0] == 403

    assert lists.take_back(admin, team_a.id, route, "team") == 204
    assert Gateway(database).answers(f"{slug}/chat", person=ravi) == UNKNOWN


def test_an_application_that_is_limited_to_its_own_list(
    console: ConsoleForTests, lists: Lists, database: Database, account: Account, team_a: Team, admin: Person
) -> None:
    with database.transaction("control_app", team_a.id) as app:
        other = insert_key(app, team_a.id, role_id=team_a.role, application="another")
    form = {"description": "", "owner_id": None, "is_disabled": False, "is_limited": True, "data_level": None}
    address = f"/api/teams/{team_a.id}/applications/{team_a.application}"
    assert console.ask(admin, "PUT", address, form)[0] == 204
    assert lists.give(admin, team_a.id, account.large, "application", to_id=str(team_a.application))[0] == 201

    gateway = Gateway(database)
    assert gateway.answers(f"{account.name}-large", key=team_a.key) == ALLOWED
    for name in (f"{account.name}-small", "chat", "default"):
        assert gateway.answers(name, key=team_a.key) == REFUSED
        assert gateway.answers(name, key=other) == ALLOWED


def test_somebody_who_manages_one_single_thing(
    console: ConsoleForTests, lists: Lists, account: Account, team_a: Team, admin: Person
) -> None:
    keeper, friend = (console.add_person(name, team_a.id, "Developer") for name in ("keeper", "friend"))
    assert lists.give(admin, team_a.id, account.large, "person", to_id=str(keeper.id), may="manage")[0] == 201
    assert lists.keep(keeper, team_a.id, account.large) == 204
    assert lists.give(keeper, team_a.id, account.large, "person", to_id=str(friend.id))[0] == 201
    assert lists.keep(keeper, team_a.id, account.small) == 403
    assert lists.give(friend, team_a.id, account.large, "person", to_id=str(keeper.id))[0] == 403


def test_whoever_leaves_loses_what_they_had(
    console: ConsoleForTests, lists: Lists, database: Database, account: Account, team_a: Team, admin: Person
) -> None:
    mina, large = console.add_person("mina", team_a.id, "Developer"), f"{account.name}-large"
    lists.keep(admin, team_a.id, account.large)
    lists.give(admin, team_a.id, account.large, "person", to_id=str(mina.id))
    assert Gateway(database).answers(large, person=mina) == ALLOWED
    assert console.ask(admin, "DELETE", f"/api/teams/{team_a.id}/members/{mina.id}")[0] == 204
    console.add_member(team_a.id, mina, "Developer")
    assert Gateway(database).answers(large, person=mina) == REFUSED


def test_access_that_ends(
    console: ConsoleForTests, lists: Lists, database: Database, account: Account, team_a: Team, admin: Person
) -> None:
    mina, large = console.add_person("mina", team_a.id, "Developer"), f"{account.name}-large"
    lists.keep(admin, team_a.id, account.large)
    past = {"to_id": str(mina.id), "ends_at": "2020-01-01T00:00:00Z"}
    assert lists.give(admin, team_a.id, account.large, "person", **past)[0] == 422
    lists.give(admin, team_a.id, account.large, "person", **past | {"ends_at": "2099-01-01T00:00:00Z"})
    assert Gateway(database).answers(large, person=mina) == ALLOWED
    with database.transaction("control_app", team_a.id, admin.id) as app:
        app.execute("UPDATE control.grants SET ends_at = now(), given_by = %s WHERE to_id = %s", [admin.id, mina.id])
    assert Gateway(database).answers(large, person=mina) == REFUSED
    grants = lists.read(admin, team_a.id, account.large)[1]["grants"]
    assert [one["is_over"] for one in grants if one["to_kind"] == "person"] == [True]


def ask_for(console: ConsoleForTests, who: Person, team: Team, thing: str, **wish: object) -> tuple[int, Any]:
    form = {"thing_id": thing, "note": "For the new menu", **wish}
    return console.ask(who, "POST", f"/api/teams/{team.id}/change-requests/access", form)


def test_asking_the_own_team(
    console: ConsoleForTests, lists: Lists, account: Account, owner: Person, team_a: Team, admin: Person
) -> None:
    mina = console.add_person("mina", team_a.id, "Developer")
    assert ask_for(console, mina, team_a, account.large)[0] == 409  # she has it already
    lists.keep(admin, team_a.id, account.large)
    status, request = ask_for(console, mina, team_a, account.large, days=30)
    assert status == 201
    assert ask_for(console, mina, team_a, account.large)[0] == 409  # one at a time

    address = f"/api/teams/{team_a.id}/change-requests/access/{request['id']}"
    assert console.ask(mina, "PUT", address, {"is_approved": True})[0] == 403
    assert console.ask(admin, "PUT", address, {"is_approved": False})[0] == 422  # not without a reason
    everywhere = console.ask(owner, "GET", "/api/platform/change-requests")[1]
    assert request["id"] not in {one["id"] for one in everywhere}  # the owner has nothing to do with it
    assert console.ask(admin, "PUT", address, {"is_approved": True})[0] == 204
    things = console.ask(mina, "GET", f"/api/teams/{team_a.id}/things")[1]
    mine = next(one for one in things if one["id"] == account.large)
    assert (mine["is_mine"], mine["mine_until"] is not None) == (True, True)
    assert console.ask(admin, "PUT", address, {"is_approved": True})[0] == 409  # only once

    # An admin asks as well, and then somebody else decides.
    lists.keep(admin, team_a.id, account.small)
    request = ask_for(console, admin, team_a, account.small)[1]
    address = f"/api/teams/{team_a.id}/change-requests/access/{request['id']}"
    assert console.ask(admin, "PUT", address, {"is_approved": True})[0] == 409


def test_asking_the_team_that_owns_it(
    console: ConsoleForTests, lists: Lists, database: Database, team_a: Team, team_b: Team, admin: Person
) -> None:
    ravi, route = console.add_person("ravi", team_b.id, "Developer"), str(team_a.route)
    assert ask_for(console, ravi, team_b, route)[0] == 404  # they do not know that it exists
    assert lists.keep(admin, team_a.id, route, is_kept=False, is_listed=True) == 204
    things = console.ask(ravi, "GET", f"/api/teams/{team_b.id}/things")[1]
    shown = next(one for one in things if one["id"] == route)
    assert (shown["is_mine"], shown["has_team"], shown["name"].endswith("/chat")) == (False, False, True)
    assert Gateway(database).answers(shown["name"], person=ravi) == REFUSED

    request = ask_for(console, ravi, team_b, route)[1]
    stranger = console.add_person("nina", team_b.id, "Admin")
    address = f"change-requests/access/{request['id']}"
    assert console.ask(stranger, "PUT", f"/api/teams/{team_b.id}/{address}", {"is_approved": True})[0] == 404
    waiting = console.ask(admin, "GET", f"/api/teams/{team_a.id}/change-requests")[1]
    seen = next(one for one in waiting if one["id"] == request["id"])
    assert (seen["requester"], seen["team_id"], seen["proposal"]["to_name"]) == ("Ravi", str(team_b.id), "Ravi")
    assert console.ask(admin, "PUT", f"/api/teams/{team_a.id}/{address}", {"is_approved": True})[0] == 204

    gateway = Gateway(database)
    assert gateway.answers(shown["name"], person=ravi) == ALLOWED
    assert gateway.answers(shown["name"], person=stranger) == REFUSED  # only ravi


def test_the_owner_of_a_thing_gives_no_more_than_its_use(
    console: ConsoleForTests, lists: Lists, team_a: Team, team_b: Team, admin: Person
) -> None:
    route, ravi = str(team_a.route), console.add_person("ravi", team_b.id, "Developer")
    for may in ("manage", "approve"):
        assert lists.give(admin, team_a.id, route, "team", to_team_id=str(team_b.id), may=may)[0] == 422
    assert lists.give(admin, team_a.id, route, "team")[0] == 422  # their own team has it already
    assert lists.give(admin, team_a.id, route, "person")[0] == 422  # which one?
    assert lists.give(admin, team_a.id, route, "person", to_id=str(ravi.id))[0] == 404  # is in the other team
    ours = {"to_team_id": str(team_b.id), "to_id": str(admin.id)}
    assert lists.give(admin, team_a.id, route, "person", **ours)[0] == 404
    gone = f"/api/teams/{team_a.id}/things/{route}/access/{uuid.uuid4()}"
    assert console.ask(admin, "DELETE", gone)[0] == 404


def test_access_to_a_box_is_not_taken_back_at_one_of_its_things(
    console: ConsoleForTests, lists: Lists, account: Account, owner: Person
) -> None:
    grants = lists.read(owner, PLATFORM, account.large)[1]["grants"]
    whole_box = next(one["id"] for one in grants if one["to_kind"] == "everyone")
    address = f"/api/teams/{PLATFORM}/things/{account.large}/access/{whole_box}"
    status, answer = console.ask(owner, "DELETE", address)
    assert (status, account.name in answer["detail"]) == (409, True)


def test_a_request_of_somebody_who_has_left(
    console: ConsoleForTests, lists: Lists, database: Database, team_a: Team, team_b: Team, admin: Person
) -> None:
    ravi, route = console.add_person("ravi", team_b.id, "Developer"), str(team_a.route)
    assert lists.keep(admin, team_a.id, route, is_kept=False, is_listed=True) == 204
    assert ask_for(console, ravi, team_b, route, application_id=str(team_a.application))[0] == 404  # not of their team
    request = ask_for(console, ravi, team_b, route)[1]
    with database.transaction("control_platform") as platform:
        platform.execute("DELETE FROM control.team_members WHERE user_id = %s", [ravi.id])
    address = f"/api/teams/{team_a.id}/change-requests/access/{request['id']}"
    status, answer = console.ask(admin, "PUT", address, {"is_approved": True})
    assert (status, "not in that team any more" in answer["detail"]) == (409, True)


def test_nobody_shares_what_nobody_has_approved(
    console: ConsoleForTests, lists: Lists, database: Database, owner: Person, team_a: Team
) -> None:
    with database.transaction("control_platform") as platform:
        add = """INSERT INTO control.providers (name, kind, base_url, is_custom, prepared_by)
                 VALUES (%s, 'openai_format', 'https://x', true, %s) RETURNING id"""
        provider = str(insert(platform, add, f"own-{uuid.uuid4().hex[:8]}", owner.id))
    assert lists.read(owner, PLATFORM, provider)[1]["grants"] == []
    assert lists.give(owner, PLATFORM, provider, "team", to_team_id=str(team_a.id))[0] == 409
    person = console.add_person("mina", team_a.id, "Admin")
    assert lists.read(person, team_a.id, provider)[0] == 404


def test_the_database_itself_keeps_a_team_out(database: Database, account: Account, team_a: Team, team_b: Team) -> None:
    """The second lock, for the day when our code forgets something."""
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        assert app.execute("SELECT count(*) FROM control.things WHERE team_id = %s", [team_b.id]).fetchone() == (0,)
        assert app.execute("DELETE FROM control.grants WHERE thing_id = %s", [account.id]).rowcount == 0
        assert app.execute("UPDATE control.things SET is_listed = true WHERE id = %s", [account.id]).rowcount == 0
    steal = """INSERT INTO control.grants (thing_id, given_in_team_id, to_kind, to_team_id, given_by)
               VALUES (%s, %s, 'team', %s, %s)"""
    look = "SELECT count(*) FROM control.usable_things(%s, NULL, NULL, NULL, NULL)"
    for statement, values in ((steal, [team_b.route, team_b.id, team_a.id, team_a.person]), (look, [team_b.id])):
        with (
            pytest.raises(Exception, match="row-level security|only ask about itself"),
            database.transaction("control_app", team_a.id, team_a.person) as app,
        ):
            app.execute(statement.encode(), values)
