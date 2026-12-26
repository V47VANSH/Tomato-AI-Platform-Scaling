"""Routes, through the console's API."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from .console import PLATFORM, ConsoleForTests, Person
from .models import MODELS
from .teams import Team, insert
from .throwaway_server import Database


@pytest.fixture
def manager(console: ConsoleForTests, team_a: Team, models: dict[str, str]) -> Person:
    return console.add_person("mina", team_a.id, "Manager")


def form(models: dict[str, str], *names: str, **changes: object) -> dict[str, object]:
    targets = [{"model_id": models[name]} for name in names]
    return {"name": "support", "strategy": "cheapest", "targets": targets, **changes}


def names_of_routes(console: ConsoleForTests, person: Person, team: uuid.UUID) -> dict[str, bool]:
    """Name -> is it the default?"""
    status, routes = console.ask(person, "GET", f"/api/teams/{team}/routes")
    assert status == 200
    return {route["name"]: route["is_default"] for route in routes}


def test_the_models_that_a_team_can_use(
    console: ConsoleForTests, database: Database, team_a: Team, manager: Person
) -> None:
    status, found = console.ask(manager, "GET", f"/api/teams/{team_a.id}/models")
    ours = [model for model in found if model["name"] in MODELS]
    assert (status, [model["name"] for model in ours]) == (200, ["rt-first", "rt-second"])
    assert ours[0]["input_micro_inr_per_mtok"] == 2  # the newest one that has begun
    assert ours[0]["provider"] == "rt-false"

    with database.connect("postgres") as administrator:
        administrator.execute("UPDATE control.teams SET is_eval = true WHERE id = %s", [team_a.id])
    found = console.ask(manager, "GET", f"/api/teams/{team_a.id}/models")[1]
    assert [model["name"] for model in found if model["name"] in MODELS] == ["rt-pretend"]
    # A test must never reach a provider that costs money, also not through a route.
    routes = names_of_routes(console, manager, team_a.id)
    assert ("rt-test" in routes, "spare" in routes) == (True, False)


def test_making_changing_and_removing_a_route(
    console: ConsoleForTests, team_a: Team, manager: Person, models: dict[str, str]
) -> None:
    base = f"/api/teams/{team_a.id}/routes"
    status, made = console.ask(manager, "POST", base, form(models, "rt-second", "rt-first"))
    assert status == 201
    address = f"{base}/{made['id']}"
    route = next(one for one in console.ask(manager, "GET", base)[1] if one["id"] == made["id"])
    assert (route["is_shared"], route["is_default"], route["strategy"]) == (False, False, "cheapest")
    assert [(one["model"], one["weight"], one["is_usable"]) for one in route["targets"]] == [
        ("rt-second", 1, True),
        ("rt-first", 1, True),
    ]

    targets = [{"model_id": models["rt-first"], "weight": 90}, {"model_id": models["rt-second"], "weight": 0}]
    assert console.ask(manager, "PUT", address, form(models, strategy="weighted", targets=targets))[0] == 204
    route = next(one for one in console.ask(manager, "GET", base)[1] if one["id"] == made["id"])
    assert [(one["model"], one["weight"]) for one in route["targets"]] == [("rt-first", 90), ("rt-second", 0)]

    assert console.ask(manager, "DELETE", address)[0] == 204
    assert console.ask(manager, "DELETE", address)[0] == 404
    first = {"name": "support", "strategy": "cheapest"} | {
        "targets": [{"model": "rt-second", "weight": 1}, {"model": "rt-first", "weight": 1}]
    }
    second = {"name": "support", "strategy": "weighted"} | {
        "targets": [{"model": "rt-first", "weight": 90}, {"model": "rt-second", "weight": 0}]
    }
    assert console.read_changes(team_a.id, "route") == [
        ("route.created", None, first),
        ("route.changed", first, second),
        ("route.removed", second, None),
    ]


def test_the_rules_of_a_route(console: ConsoleForTests, team_a: Team, manager: Person, models: dict[str, str]) -> None:
    base = f"/api/teams/{team_a.id}/routes"
    rules = {
        "tries": 1,
        "go_on_after": [400],
        "settings": {"temperature": 0.2},
        "headers": {"X-Region": "south"},
        "only_for": [{"about": "label", "label": "region", "values": ["south"]}],
    }
    targets = [{"model_id": models["rt-first"], "rules": rules}, {"model_id": models["rt-second"]}]
    wish = form(models, strategy="in_order", targets=targets, keeps_model_s=600, slow_after_ms=3000, is_personal=True)
    status, made = console.ask(manager, "POST", base, wish)
    assert status == 201

    route = next(one for one in console.ask(manager, "GET", base)[1] if one["id"] == made["id"])
    assert (route["strategy"], route["keeps_model_s"], route["slow_after_ms"]) == ("in_order", 600, 3000)
    assert route["is_personal"]
    first, second = (target["rules"] for target in route["targets"])
    assert {name: first[name] for name in rules} == rules
    assert (first["pause_ms"], second["tries"], second["only_for"]) == (None, None, [])

    log = console.read_changes(team_a.id, "route")[-1][2]
    assert log["targets"][0]["rules"] == rules
    assert "rules" not in log["targets"][1]


def test_a_model_that_gets_copies(
    console: ConsoleForTests, team_a: Team, manager: Person, models: dict[str, str]
) -> None:
    base = f"/api/teams/{team_a.id}/routes"
    copies = {"shadow": {"model_id": models["rt-second"], "percent": 10}}
    status, made = console.ask(manager, "POST", base, form(models, "rt-first", **copies))
    assert status == 201, made
    route = next(one for one in console.ask(manager, "GET", base)[1] if one["id"] == made["id"])
    assert route["shadow"] == {
        "model_id": models["rt-second"],
        "model": "rt-second",
        "percent": 10,
        "is_usable": True,
    }
    assert console.read_changes(team_a.id, "route")[-1][2]["copies"] == {"model": "rt-second", "percent": 10}

    assert console.ask(manager, "PUT", f"{base}/{made['id']}", form(models, "rt-first"))[0] == 204
    route = next(one for one in console.ask(manager, "GET", base)[1] if one["id"] == made["id"])
    assert route["shadow"] is None


@pytest.mark.parametrize(
    ("model", "percent", "reason"),
    [
        ("rt-first", 10, "answers in this virtual model already"),
        ("rt-off", 10, "switched off"),
        ("rt-pretend", 10, "does not exist"),
        ("rt-second", 0, ""),
        ("rt-second", 101, ""),
    ],
)
def test_copies_that_would_not_work(
    console: ConsoleForTests,
    team_a: Team,
    manager: Person,
    models: dict[str, str],
    model: str,
    percent: int,
    reason: str,
) -> None:
    wish = form(models, "rt-first", shadow={"model_id": models[model], "percent": percent})
    status, refusal = console.ask(manager, "POST", f"/api/teams/{team_a.id}/routes", wish)
    assert (status, reason in str(refusal)) == (422, True), refusal


def test_nobody_makes_copies_at_the_cost_of_all_teams(console: ConsoleForTests, models: dict[str, str]) -> None:
    admin = console.add_person("petra", PLATFORM, "Admin")
    wish = form(models, "rt-first", shadow={"model_id": models["rt-second"], "percent": 10})
    status, refusal = console.ask(admin, "POST", "/api/platform/routes", wish)
    assert (status, "Copies cost the team that asks" in refusal["detail"]) == (422, True)


@pytest.mark.parametrize(
    ("names", "changes", "status"),
    [
        (["rt-off"], {}, 422),
        (["rt-pretend"], {}, 422),
        (["rt-first", "rt-first"], {}, 422),
        ([], {}, 422),
        (["rt-first"], {"strategy": "luck"}, 422),
        (["rt-first"], {"name": "Support"}, 422),
        (["rt-first"], {"name": "chat"}, 409),  # the team has one
        (["rt-first"], {"name": "rt-second"}, 409),  # a model
    ],
)
def test_a_route_that_would_not_work(
    console: ConsoleForTests,
    team_a: Team,
    manager: Person,
    models: dict[str, str],
    names: list[str],
    changes: dict[str, object],
    status: int,
) -> None:
    answer = console.ask(manager, "POST", f"/api/teams/{team_a.id}/routes", form(models, *names, **changes))
    assert answer[0] == status
    assert "support" not in names_of_routes(console, manager, team_a.id)


def test_a_weighted_route_needs_a_weight(
    console: ConsoleForTests, team_a: Team, manager: Person, models: dict[str, str]
) -> None:
    base = f"/api/teams/{team_a.id}/routes"
    targets = [{"model_id": models["rt-first"], "weight": 0}]
    status, refusal = console.ask(manager, "POST", base, form(models, strategy="weighted", targets=targets))
    assert (status, "weight above 0" in refusal["detail"]) == (422, True)
    for weight in (-1, 101):
        targets = [{"model_id": models["rt-first"], "weight": weight}]
        assert console.ask(manager, "POST", base, form(models, strategy="weighted", targets=targets))[0] == 422


def test_the_default_route(console: ConsoleForTests, team_a: Team, manager: Person) -> None:
    address = f"/api/teams/{team_a.id}/default-route"
    assert names_of_routes(console, manager, team_a.id)["default"] is True
    assert console.ask(manager, "PUT", address, {"route_id": str(team_a.route)})[0] == 204
    routes = names_of_routes(console, manager, team_a.id)
    assert [name for name, is_default in routes.items() if is_default] == ["chat"]
    status, refusal = console.ask(manager, "DELETE", f"/api/teams/{team_a.id}/routes/{team_a.route}")
    assert (status, "default virtual model of your team" in refusal["detail"]) == (409, True)

    assert console.ask(manager, "PUT", address, {"route_id": None})[0] == 204
    assert names_of_routes(console, manager, team_a.id)["default"] is True
    assert console.ask(manager, "DELETE", f"/api/teams/{team_a.id}/routes/{team_a.route}")[0] == 204
    assert [change[1:] for change in console.read_changes(team_a.id, "route")][:2] == [
        ({"default_route": "default"}, {"default_route": "chat"}),
        ({"default_route": "chat"}, {"default_route": None}),
    ]


def test_a_route_that_is_removed_while_somebody_chooses_it(
    console: ConsoleForTests, database: Database, team_a: Team, manager: Person, models: dict[str, str]
) -> None:
    route = console.ask(manager, "POST", f"/api/teams/{team_a.id}/routes", form(models, "rt-first"))[1]["id"]
    choose = ("PUT", f"/api/teams/{team_a.id}/default-route", {"route_id": route})
    with ThreadPoolExecutor(1) as pool:
        with database.transaction("control_app", team_a.id) as somebody:
            somebody.execute("DELETE FROM control.routes WHERE id = %s", [route])
            # This one still sees the route, and has to wait.
            choice = pool.submit(console.ask, manager, *choose, is_too_late=True)
            database.wait_until_somebody_waits()
        status, refusal = choice.result()  # the removal is saved now
    assert (status, refusal["code"]) == (409, "conflict")
    assert console.ask(manager, *choose)[0] == 404


def test_routes_of_others_cannot_be_used(
    console: ConsoleForTests, database: Database, team_a: Team, team_b: Team, manager: Person, models: dict[str, str]
) -> None:
    with database.transaction("control_platform") as platform:
        rows = platform.execute("SELECT name, id FROM control.routes WHERE team_id IS NULL").fetchall()
    shared = dict(rows)
    default = f"/api/teams/{team_a.id}/default-route"
    assert console.ask(manager, "PUT", default, {"route_id": str(shared["spare"])})[0] == 204
    for route in (team_b.route, shared["rt-test"], uuid.uuid4()):  # "rt-test" has only pretend models
        assert console.ask(manager, "PUT", default, {"route_id": str(route)})[0] == 404
    for route in (team_b.route, shared["spare"]):
        address = f"/api/teams/{team_a.id}/routes/{route}"
        assert console.ask(manager, "PUT", address, form(models, "rt-first"))[0] == 404
        assert console.ask(manager, "DELETE", address)[0] == 404
    assert "rt-test" not in names_of_routes(console, manager, team_a.id)


def test_who_may_not_change_routes(
    console: ConsoleForTests, team_a: Team, manager: Person, models: dict[str, str]
) -> None:
    base = f"/api/teams/{team_a.id}/routes"
    developer = console.add_person("dev", team_a.id, "Developer")
    boss = console.add_person("boss", PLATFORM, "Admin")
    for person, status in ((developer, 403), (boss, 404)):
        assert console.ask(person, "GET", base)[0] == 200
        assert console.ask(person, "POST", base, form(models, "rt-first"))[0] == status
        assert console.ask(person, "PUT", f"/api/teams/{team_a.id}/default-route", {"route_id": None})[0] == status


def test_all_models_of_a_route_are_of_one_kind(
    console: ConsoleForTests, team_a: Team, manager: Person, models: dict[str, str], database: Database
) -> None:
    vectors = []
    with database.transaction("control_platform") as platform:
        for name, upstream in (("a", "BAAI/bge-m3"), ("b", "bge-m3"), ("c", "another")):
            vectors.append(
                insert(
                    platform,
                    """INSERT INTO control.models (provider_id, alias, kind, upstream_name, context_window)
                       SELECT provider_id, %s, 'embedding', %s, 1000 FROM control.models WHERE id = %s RETURNING id""",
                    f"rt-vectors-{name}-{uuid.uuid4()}",
                    upstream,
                    models["rt-first"],
                )
            )
            platform.execute(
                "INSERT INTO control.model_prices VALUES (default, %s, 1, 0, 90, 'https://p.example', '2026-01-01')",
                [vectors[-1]],
            )
    first, second, different = map(str, vectors)

    def save(*chosen: str) -> tuple[int, dict[str, str]]:
        targets = [{"model_id": model, "weight": 1} for model in chosen]
        form = {"name": f"vectors-{len(chosen)}", "strategy": "cheapest", "targets": targets}
        return console.ask(manager, "POST", f"/api/teams/{team_a.id}/routes", form)

    assert save(first, models["rt-first"])[0] == 422  # a chat and an embedding
    assert save(first, different)[0] == 422  # their numbers cannot be compared
    status, made = save(first, second)
    assert status == 201, made

    routes = console.ask(manager, "GET", f"/api/teams/{team_a.id}/routes")[1]
    assert [route["kind"] for route in routes if route["id"] == made["id"]] == ["embedding"]
    chosen = {"route_id": made["id"]}
    assert console.ask(manager, "PUT", f"/api/teams/{team_a.id}/default-route", chosen)[0] == 422
