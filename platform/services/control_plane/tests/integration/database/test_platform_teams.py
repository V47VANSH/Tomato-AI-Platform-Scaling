"""What the Platform team does with teams, roles and routes of all teams, and with models."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team
from .throwaway_server import Database

RUPEE = 1_000_000


@pytest.fixture
def boss(console: ConsoleForTests) -> Person:
    return console.add_person("boss", PLATFORM, "Admin")


@pytest.fixture
def second(console: ConsoleForTests) -> Person:
    """The platform's Manager may look at everything, and change nothing here."""
    return console.add_person("mina", PLATFORM, "Manager")


def find_team(console: ConsoleForTests, person: Person, team: object, **which: bool) -> dict[str, Any]:
    status, teams = console.ask(
        person, "GET", f"/api/platform/teams?are_test_teams={which.get('are_test_teams', False)}"
    )
    assert status == 200
    found: dict[str, Any] = next((one for one in teams if one["id"] == str(team)), {})
    return found


# Teams


def test_a_new_team_with_its_first_admin(console: ConsoleForTests, boss: Person) -> None:
    slug = f"t-{uuid.uuid4().hex[:8]}"
    status, made = console.ask(boss, "POST", "/api/platform/teams", {"slug": slug, "name": "Dining"})
    assert status == 201
    status, refusal = console.ask(boss, "POST", "/api/platform/teams", {"slug": slug, "name": "Again"})
    assert (status, refusal["code"]) == (409, "conflict")

    ann = console.add_person("ann")
    assert console.ask(boss, "PUT", f"/api/platform/teams/{made['id']}/admins/{ann.id}")[0] == 204
    assert console.ask(ann, "GET", f"/api/teams/{made['id']}")[1]["role"] == "Admin"
    line = find_team(console, boss, made["id"])
    assert line == {
        **{"id": made["id"], "slug": slug, "name": "Dining", "is_platform": False, "is_test": False},
        **{"is_disabled": False, "members": 1, "admins": ["Ann"], "keys": 0, "month_spent_micro_inr": 0},
        **{"month_limit_micro_inr": None, "month_cap_micro_inr": None, "refund_rules": None},
    }
    assert [action for action, _, _ in console.read_changes(uuid.UUID(made["id"]), "team")] == ["team.created"]


def test_one_name_wanted_by_two_people_at_the_same_moment(
    console: ConsoleForTests, database: Database, boss: Person
) -> None:
    """Both see that it is free. The database gives it to the first one, and the other one hears what happened."""
    form = {"slug": f"t-{uuid.uuid4().hex[:8]}", "name": "Dining"}
    with ThreadPoolExecutor(1) as pool:
        with database.transaction("control_platform") as somebody:
            somebody.execute("INSERT INTO control.teams (slug, name) VALUES (%(slug)s, %(name)s)", form)
            slower = pool.submit(console.ask, boss, "POST", "/api/platform/teams", form, is_too_late=True)
            database.wait_until_somebody_waits()
        status, refusal = slower.result()  # the first one's team is saved now
    assert (status, refusal["code"]) == (409, "conflict")


def test_a_disabled_team_is_gone_for_its_people_and_can_come_back(
    console: ConsoleForTests, team_a: Team, boss: Person
) -> None:
    ann = console.add_person("ann", team_a.id, "Admin")
    address = f"/api/platform/teams/{team_a.id}"
    assert console.ask(boss, "PUT", address, {"name": "Old", "is_disabled": True})[0] == 204
    assert console.ask(ann, "GET", f"/api/teams/{team_a.id}")[0] == 404
    assert find_team(console, boss, team_a.id)["is_disabled"] is True
    assert console.ask(boss, "PUT", address, {"name": "New", "is_disabled": False})[0] == 204
    assert console.ask(ann, "GET", f"/api/teams/{team_a.id}")[1]["team"]["name"] == "New"
    changes = console.read_changes(team_a.id, "team")
    assert changes[-1][1:] == ({"name": "Old", "is_disabled": True}, {"name": "New", "is_disabled": False})


def test_the_platform_team_stays(console: ConsoleForTests, boss: Person) -> None:
    form = {"name": "Platform", "is_disabled": True}
    status, refusal = console.ask(boss, "PUT", f"/api/platform/teams/{PLATFORM}", form)
    assert (status, "cannot be disabled" in refusal["detail"]) == (409, True)
    assert console.ask(boss, "PUT", f"/api/platform/teams/{uuid.uuid4()}", form)[0] == 404


def test_test_teams_come_only_when_asked_for(
    console: ConsoleForTests, database: Database, team_a: Team, boss: Person
) -> None:
    with database.connect("postgres") as administrator:
        administrator.execute("UPDATE control.teams SET is_eval = true WHERE id = %s", [team_a.id])
    assert find_team(console, boss, team_a.id) == {}
    assert find_team(console, boss, team_a.id, are_test_teams=True)["is_test"] is True


# An admin from the platform


def test_the_teams_admins_are_told_about_an_admin_from_the_platform(
    console: ConsoleForTests, team_a: Team, boss: Person
) -> None:
    ann = console.add_person("ann", team_a.id, "Admin")
    vera = console.add_person("vera", team_a.id, "Viewer")
    assert console.ask(ann, "GET", f"/api/teams/{team_a.id}")[1]["admins_from_the_platform"] == []
    assert console.ask(boss, "PUT", f"/api/platform/teams/{team_a.id}/admins/{boss.id}")[0] == 204

    told = console.ask(ann, "GET", f"/api/teams/{team_a.id}")[1]["admins_from_the_platform"]
    assert [(one["person"], one["by"]) for one in told] == [("Boss", "Boss")]
    assert console.ask(vera, "GET", f"/api/teams/{team_a.id}")[1]["admins_from_the_platform"] == []
    assert console.read_changes(team_a.id, "member") == [("member.admin_assigned", None, {"role": "Admin"})]

    # Somebody who is there already becomes an admin.
    assert console.ask(boss, "PUT", f"/api/platform/teams/{team_a.id}/admins/{vera.id}")[0] == 204
    assert console.read_changes(team_a.id, "member")[-1][1:] == ({"role": "Viewer"}, {"role": "Admin"})


def test_nobody_becomes_an_admin_of_the_platform_through_somebody_who_is_none(console: ConsoleForTests) -> None:
    role = console.make_role(PLATFORM, "platform.team_admins.assign", "platform.settings.read")
    helper = console.add_person("helper", PLATFORM, role)
    address = f"/api/platform/teams/{PLATFORM}/admins/{helper.id}"
    status, refusal = console.ask(helper, "PUT", address)
    assert (status, refusal["code"]) == (403, "not_allowed")


def test_an_admin_who_cannot_sign_in_helps_nobody(console: ConsoleForTests, team_a: Team, boss: Person) -> None:
    gone = console.add_person("gone")
    assert console.ask(boss, "POST", f"/api/platform/accounts/{gone.id}/disable")[0] == 204
    for person, team in ((gone.id, team_a.id), (uuid.uuid4(), team_a.id), (boss.id, uuid.uuid4())):
        assert console.ask(boss, "PUT", f"/api/platform/teams/{team}/admins/{person}")[0] == 404


# Caps


def test_a_cap_can_be_set_and_lowered_and_not_raised(
    console: ConsoleForTests, team_a: Team, boss: Person, second: Person
) -> None:
    """The test team has a budget of 5 rupees a month, and none for a day."""
    base = f"/api/platform/teams/{team_a.id}/caps"

    def month() -> tuple[int, int]:
        line = find_team(console, second, team_a.id)
        return line["month_limit_micro_inr"], line["month_cap_micro_inr"]

    assert console.ask(boss, "PUT", f"{base}/month", {"cap_micro_inr": 9 * RUPEE})[0] == 204
    assert month() == (5 * RUPEE, 9 * RUPEE)
    status, refusal = console.ask(boss, "PUT", f"{base}/month", {"cap_micro_inr": 9 * RUPEE + 1})
    assert (status, refusal["code"]) == (409, "needs_a_second_person")
    assert console.ask(boss, "PUT", f"{base}/month", {"cap_micro_inr": 3 * RUPEE})[0] == 204
    assert month() == (3 * RUPEE, 3 * RUPEE)  # the budget comes down with it

    assert console.ask(boss, "PUT", f"{base}/day", {"cap_micro_inr": 7})[0] == 204
    vera = console.add_person("vera", team_a.id, "Viewer")
    day = console.ask(vera, "GET", f"/api/teams/{team_a.id}/budgets")[1][0]
    assert (day["limit_micro_inr"], day["cap_micro_inr"]) == (7, 7)

    assert console.ask(boss, "PUT", f"/api/platform/teams/{uuid.uuid4()}/caps/day", {"cap_micro_inr": 7})[0] == 404
    assert console.read_changes(team_a.id, "budget")[1] == (
        *("budget.cap_set", {"cap_micro_inr": 9 * RUPEE}),
        {"cap_micro_inr": 3 * RUPEE},
    )


# What all teams share


def test_a_role_for_all_teams(console: ConsoleForTests, team_a: Team, boss: Person) -> None:
    name = f"Auditor {uuid.uuid4().hex[:6]}"
    form = {"name": name, "permissions": ["usage.read"]}
    status, made = console.ask(boss, "POST", "/api/platform/roles", form)
    assert status == 201
    ann = console.add_person("ann", team_a.id, "Admin")
    roles = console.ask(ann, "GET", f"/api/teams/{team_a.id}/roles")[1]
    assert [(role["is_shared"], role["is_default"]) for role in roles if role["id"] == made["id"]] == [(True, False)]
    assert console.ask(ann, "PUT", f"/api/teams/{team_a.id}/roles/{made['id']}", form)[0] == 404

    vera = console.add_person("vera", team_a.id, uuid.UUID(made["id"]))
    address = f"/api/platform/roles/{made['id']}"
    assert console.ask(boss, "PUT", address, {"name": name, "permissions": ["usage.read", "messages.read"]})[0] == 204
    assert console.ask(vera, "GET", f"/api/teams/{team_a.id}")[1]["permissions"] == ["messages.read", "usage.read"]
    listed = next(role for role in console.ask(boss, "GET", "/api/platform/roles")[1] if role["id"] == made["id"])
    assert (listed["people"], listed["keys"]) == (1, 0)
    assert console.ask(boss, "DELETE", address)[0] == 409
    assert console.ask(ann, "DELETE", f"/api/teams/{team_a.id}/members/{vera.id}")[0] == 204
    assert console.ask(boss, "DELETE", address)[0] == 204


def test_a_role_for_all_teams_never_runs_the_platform(console: ConsoleForTests, boss: Person) -> None:
    form = {"name": "Boss", "permissions": ["platform.teams.manage"]}
    status, refusal = console.ask(boss, "POST", "/api/platform/roles", form)
    assert (status, "rights of the Platform team" in refusal["detail"]) == (422, True)


def test_the_default_roles_and_a_teams_own_are_not_the_platforms_to_change(
    console: ConsoleForTests, team_a: Team, boss: Person
) -> None:
    form = {"name": "Mine", "permissions": ["usage.read"]}
    default = console.find_role(team_a.id, "Viewer")
    for role, status in ((default, 409), (team_a.role, 404)):
        assert console.ask(boss, "PUT", f"/api/platform/roles/{role}", form)[0] == status
        assert console.ask(boss, "DELETE", f"/api/platform/roles/{role}")[0] == status


# Providers, models, prices and shared routes


@pytest.fixture
def model(database: Database) -> tuple[str, str, str]:
    """The ids of a provider and its model, and their name."""
    name = f"m-{uuid.uuid4().hex[:8]}"
    with database.transaction("control_platform") as platform:
        row = platform.execute(
            """WITH provider AS (
                 INSERT INTO control.providers (name, kind, base_url, credential_env)
                 VALUES (%s, 'openai_format', 'https://x.example', 'X_KEY') RETURNING id
               )
               INSERT INTO control.models (provider_id, alias, upstream_name, context_window)
               SELECT id, %s, 'x', 1000 FROM provider RETURNING provider_id, id""",
            [name, name],
        ).fetchone()
        platform.execute(
            """INSERT INTO control.routes (name, strategy) VALUES ('default', 'fastest') ON CONFLICT DO NOTHING"""
        )
    assert row is not None
    return str(row[0]), str(row[1]), name


def find_provider(console: ConsoleForTests, person: Person, provider: str) -> dict[str, Any]:
    status, providers = console.ask(person, "GET", "/api/platform/provider-accounts")
    assert status == 200
    found: dict[str, Any] = next(one for one in providers if one["id"] == provider)
    return found


def test_switching_and_judging_a_model(
    console: ConsoleForTests, boss: Person, second: Person, model: tuple[str, str, str]
) -> None:
    provider_id, model_id, name = model
    here = f"/api/teams/{PLATFORM}/provider-accounts/{provider_id}"
    judged = {"enabled": False, "quality": 0.75}
    assert console.ask(boss, "PUT", f"{here}/switch", {"enabled": False})[0] == 204
    assert console.ask(boss, "PUT", f"{here}/models/{model_id}/switch", judged)[0] == 204
    provider = find_provider(console, second, provider_id)
    assert (provider["enabled"], provider["credential_env"], provider["is_custom"]) == (False, "X_KEY", False)
    (found,) = provider["models"]
    assert (found["name"], found["enabled"], found["quality"], found["prices"]) == (name, False, 0.75, [])
    before = {"name": name, "enabled": True, "is_slow": False, "quality": None}
    after = {"name": name, "enabled": False, "is_slow": False, "quality": 0.75}
    assert ("model.changed", before, after) in console.read_changes(PLATFORM, "model")
    # A key from the console takes the place of the one from the variable.
    assert console.ask(boss, "PUT", f"{here}/secrets", {"credential": "new"})[0] == 204
    provider = find_provider(console, second, provider_id)
    assert (provider["credential_env"], provider["has_credential"]) == (None, True)


def test_a_new_price_leaves_the_old_one(
    console: ConsoleForTests, boss: Person, second: Person, model: tuple[str, str, str]
) -> None:
    provider_id, model_id, _ = model
    address = f"/api/platform/models/{model_id}/prices"
    for price in (4, 6):
        form = {"input_micro_inr_per_mtok": price, "output_micro_inr_per_mtok": 9, "source_url": "https://p.example/"}
        assert console.ask(boss, "POST", address, form)[0] == 204
    prices = find_provider(console, second, provider_id)["models"][0]["prices"]
    assert [price["input_micro_inr_per_mtok"] for price in prices] == [6, 4]
    assert console.ask(second, "POST", address, form)[0] == 403
    assert console.ask(boss, "POST", address, {**form, "source_url": "a friend told me"})[0] == 422
    a_slip = {**form, "output_micro_inr_per_mtok": 10**11 + 1}  # a micro-rupee more than ₹100,000
    assert console.ask(boss, "POST", address, a_slip)[0] == 422
    assert console.ask(boss, "POST", f"/api/platform/models/{uuid.uuid4()}/prices", form)[0] == 404


def test_a_route_for_all_teams(
    console: ConsoleForTests, team_a: Team, boss: Person, model: tuple[str, str, str]
) -> None:
    _, model_id, _ = model
    form = {"input_micro_inr_per_mtok": 1, "output_micro_inr_per_mtok": 1, "source_url": "https://p.example/"}
    assert console.ask(boss, "POST", f"/api/platform/models/{model_id}/prices", form)[0] == 204
    name = f"r-{uuid.uuid4().hex[:8]}"
    route = {"name": name, "strategy": "fastest", "targets": [{"model_id": model_id}]}
    status, made = console.ask(boss, "POST", "/api/platform/routes", route)
    assert status == 201
    address = f"/api/platform/routes/{made['id']}"
    ann = console.add_person("ann", team_a.id, "Admin")
    default = f"/api/teams/{team_a.id}/default-route"
    assert console.ask(ann, "PUT", default, {"route_id": made["id"]})[0] == 204
    status, refusal = console.ask(boss, "DELETE", address)
    assert (status, "default virtual model of 1 teams" in refusal["detail"]) == (409, True)
    assert console.ask(boss, "PUT", address, {**route, "strategy": "cheapest"})[0] == 204
    listed = next(one for one in console.ask(ann, "GET", f"/api/teams/{team_a.id}/routes")[1] if one["name"] == name)
    assert (listed["strategy"], listed["is_shared"], listed["is_default"]) == ("cheapest", True, True)
    assert console.ask(ann, "PUT", default, {"route_id": None})[0] == 204
    assert console.ask(boss, "DELETE", address)[0] == 204
    assert console.ask(boss, "DELETE", f"/api/platform/routes/{team_a.route}")[0] == 404  # a team's own


def test_the_route_that_everybody_falls_back_to_stays(
    console: ConsoleForTests, boss: Person, model: tuple[str, str, str]
) -> None:
    _, model_id, _ = model
    routes = console.ask(boss, "GET", "/api/platform/routes")[1]
    (fallback,) = [route for route in routes if route["is_default"]]
    address = f"/api/platform/routes/{fallback['id']}"
    form = {"name": "other", "strategy": "fastest", "targets": [{"model_id": model_id}]}
    for method, body in (("PUT", form), ("DELETE", None)):
        status, refusal = console.ask(boss, method, address, body)
        assert (status, "Teams without a virtual model" in refusal["detail"]) == (409, True)


# Who may


def test_who_may_not(console: ConsoleForTests, team_a: Team, second: Person) -> None:
    changes = [
        ("POST", "teams", {"slug": "x", "name": "X"}),
        ("PUT", f"teams/{team_a.id}", {"name": "X", "is_disabled": True}),
        ("PUT", f"teams/{team_a.id}/admins/{second.id}", None),
        ("PUT", f"teams/{team_a.id}/caps/day", {"cap_micro_inr": 1}),
        ("POST", "roles", {"name": "X", "permissions": []}),
        ("DELETE", f"teams/{team_a.id}/provider-accounts/{uuid.uuid4()}/approval", None),
    ]
    ann = console.add_person("ann", team_a.id, "Admin")
    for method, address, form in changes:
        assert console.ask(second, method, f"/api/platform/{address}", form)[0] == 403, address
        assert console.ask(ann, method, f"/api/platform/{address}", form)[0] == 404, address
