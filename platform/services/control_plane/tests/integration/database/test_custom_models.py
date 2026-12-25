"""Custom models: somebody types in an address and a key, tries it, and a second person opens it for all teams."""

import base64
import json
import uuid
from typing import Any

import psycopg
import pytest
from control_plane.database.connection import connect
from control_plane.domain.change_requests import BiggerCap, NewEndpoint
from control_plane.domain.sealing import read_key
from control_plane.services.gateway_settings import GatewaySettings
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from psycopg.errors import CheckViolation, InsufficientPrivilege

from .console import NAMES, PLATFORM, ConsoleForTests, Person
from .teams import Team
from .throwaway_server import ENCRYPTION_KEY, Database, make_settings

MODELS = "/api/platform/custom-models"
REQUESTS = "/api/platform/change-requests"
YES = {"is_approved": True}
SECRET = "sk-invented-and-secret"  # noqa: S105


@pytest.fixture
def maker(console: ConsoleForTests) -> Person:
    """The lowest role of the Platform team that may prepare models."""
    return console.add_person("dev", PLATFORM, "Developer")


@pytest.fixture
def approver(console: ConsoleForTests) -> Person:
    return console.add_person("mina", PLATFORM, "Manager")


@pytest.fixture
def boss(console: ConsoleForTests) -> Person:
    return console.add_person("boss", PLATFORM, "Admin")


def describe(**changes: object) -> dict[str, object]:
    """What somebody types in. Every name is new, because models are never deleted."""
    return {
        **{"name": f"own-{uuid.uuid4().hex[:8]}", "base_url": "https://models.example/v1/chat/completions"},
        **{"credential": SECRET, "upstream_name": "llama-of-our-own", "context_window": 8192},
        **{"supports_tools": True, "supports_json_schema": False},
        **{"input_micro_inr_per_mtok": 5_000_000, "output_micro_inr_per_mtok": 7_000_000},
    } | changes


def prepare(console: ConsoleForTests, person: Person, **changes: object) -> tuple[str, str]:
    """Return its id and its name."""
    form = describe(**changes)
    status, made = console.ask(person, "POST", MODELS, form)
    assert status == 201, made
    return made["id"], str(form["name"])


def ask_for_it(console: ConsoleForTests, person: Person, model: str) -> tuple[int, Any]:
    return console.ask(person, "POST", f"{REQUESTS}/endpoints", {"provider_id": model, "note": "Cheaper for summaries"})


def find_provider(console: ConsoleForTests, person: Person, name: str) -> dict[str, Any]:
    providers = console.ask(person, "GET", "/api/platform/providers")[1]
    found: dict[str, Any] = next(one for one in providers if one["name"] == name)
    return found


def find_for_gateways(console: ConsoleForTests, name: str) -> dict[str, Any] | None:
    """What a gateway is told about this provider, or None."""

    async def read() -> bytes:
        connections = connect(make_settings(console.database))
        try:
            return (await GatewaySettings(connections.snapshot).get_newest()).document
        finally:
            await connections.close()

    assert console.client.portal is not None
    providers = json.loads(console.client.portal.call(read))["providers"]
    return next((one for one in providers if one["name"] == name), None)


def list_models(console: ConsoleForTests, person: Person, team: uuid.UUID) -> list[str]:
    status, models = console.ask(person, "GET", f"/api/teams/{team}/models")
    assert status == 200
    return [one["name"] for one in models]


def open_credential(sealed: str, address: str) -> str:
    """As the gateway does it in Go."""
    content = base64.b64decode(sealed.partition(".")[2])
    key = AESGCM(read_key(ENCRYPTION_KEY))
    return key.decrypt(content[:12], content[12:], f"tomato-credential-1\n{address}".encode()).decode()


# From the first try to all teams


def test_from_preparing_it_to_all_teams(
    console: ConsoleForTests, maker: Person, approver: Person, team_a: Team
) -> None:
    teammate = console.add_person("ann", team_a.id, "Admin")
    model, name = prepare(console, maker)

    prepared = find_for_gateways(console, name)
    assert prepared is not None
    assert prepared["only_team_id"] == str(PLATFORM)
    assert (prepared["base_url"], prepared["is_custom"]) == ("https://models.example/v1", True)
    assert name in list_models(console, maker, PLATFORM)
    assert name not in list_models(console, teammate, team_a.id)

    status, request = ask_for_it(console, maker, model)
    assert status == 201
    shown = find_provider(console, approver, name)
    assert (shown["is_approved"], shown["preparer"], shown["waiting_request"]) == (False, "Dev", request["id"])
    waiting = next(one for one in console.ask(approver, "GET", REQUESTS)[1] if one["id"] == request["id"])
    assert (waiting["requester"], waiting["note"]) == ("Dev", "Cheaper for summaries")
    assert waiting["proposal"] == {
        **{"kind": "endpoint", "provider_id": model, "name": name, "base_url": "https://models.example/v1"},
        **{"upstream_name": "llama-of-our-own", "context_window": 8192},
        **{"supports_tools": True, "supports_json_schema": False},
        **{"input_micro_inr_per_mtok": 5_000_000, "output_micro_inr_per_mtok": 7_000_000},
        "price_source": "https://models.example/v1/chat/completions",
    }

    assert console.ask(approver, "PUT", f"{REQUESTS}/endpoints/{request['id']}", YES)[0] == 204
    approved = find_for_gateways(console, name)
    assert approved is not None
    assert approved["only_team_id"] is None
    assert name in list_models(console, teammate, team_a.id)
    shown = find_provider(console, approver, name)
    assert (shown["is_approved"], shown["waiting_request"]) == (True, None)

    actions = [action for person, action in console.read_log(None) if person in {str(maker.id), str(approver.id)}]
    assert actions == ["provider.prepared", "request.created", "request.approved"]


def test_a_refused_one_cannot_even_be_tried(console: ConsoleForTests, maker: Person, approver: Person) -> None:
    model, name = prepare(console, maker)
    decision = f"{REQUESTS}/endpoints/{ask_for_it(console, maker, model)[1]['id']}"
    assert console.ask(approver, "PUT", decision, {"is_approved": False})[0] == 422  # nobody would know why
    assert find_for_gateways(console, name) is not None
    assert console.ask(approver, "PUT", decision, {"is_approved": False, "reason": "Too slow"})[0] == 204
    assert find_for_gateways(console, name) is None

    # Whoever repairs it can try it, and ask, again.
    assert console.ask(maker, "PUT", f"{MODELS}/{model}", describe(name=name, context_window=4096))[0] == 204
    assert find_for_gateways(console, name) is not None
    status, request = ask_for_it(console, maker, model)
    assert status == 201
    assert console.ask(approver, "PUT", f"{REQUESTS}/endpoints/{request['id']}", YES)[0] == 204


# Its key


def test_the_key_opens_only_for_its_address(console: ConsoleForTests, maker: Person) -> None:
    _, name = prepare(console, maker)
    told = find_for_gateways(console, name)
    assert told is not None
    assert (told["credential_env"], SECRET in str(told)) == (None, False)
    assert open_credential(told["credential_sealed"], "https://models.example/v1") == SECRET
    with pytest.raises(InvalidTag):
        open_credential(told["credential_sealed"], "https://other.example/v1")


def test_the_key_is_never_shown(console: ConsoleForTests, maker: Person, approver: Person) -> None:
    model, name = prepare(console, maker)
    ask_for_it(console, maker, model)
    assert find_provider(console, approver, name)["credential"] == "stored"
    for address in ("/api/platform/providers", REQUESTS, "/api/platform/audit-log", f"/api/teams/{PLATFORM}/models"):
        answer = console.client.get(address, headers=approver.headers)
        assert (answer.status_code, SECRET in answer.text) == (200, False), address
    [(_, before, after)] = [one for one in console.read_changes(None, "provider") if one[2].get("name") == name]
    assert (before, after["has_credential"], SECRET in str(after)) == (None, True, False)


def test_a_server_that_needs_no_key(console: ConsoleForTests, maker: Person) -> None:
    form = describe()
    del form["credential"]
    assert console.ask(maker, "POST", MODELS, form)[0] == 201
    told = find_for_gateways(console, str(form["name"]))
    assert told is not None
    assert told["credential_sealed"] is None


def test_the_key_stays_only_at_its_address(console: ConsoleForTests, maker: Person) -> None:
    """Otherwise somebody could change the address to a server of their own, and read our key there."""
    model, name = prepare(console, maker)
    form = describe(name=name)
    del form["credential"]
    assert console.ask(maker, "PUT", f"{MODELS}/{model}", form)[0] == 204
    told = find_for_gateways(console, name)
    assert told is not None
    assert open_credential(told["credential_sealed"], "https://models.example/v1") == SECRET

    moved = form | {"base_url": "https://other.example/v1"}
    status, refusal = console.ask(maker, "PUT", f"{MODELS}/{model}", moved)
    assert (status, "key for it again" in refusal["detail"]) == (422, True)
    assert console.ask(maker, "PUT", f"{MODELS}/{model}", moved | {"credential": "another"})[0] == 204
    told = find_for_gateways(console, name)
    assert told is not None
    assert open_credential(told["credential_sealed"], "https://other.example/v1") == "another"
    assert console.ask(maker, "PUT", f"{MODELS}/{model}", form | {"credential": ""})[0] == 204
    told = find_for_gateways(console, name)
    assert told is not None
    assert told["credential_sealed"] is None


def test_an_admin_replaces_the_key_also_after_the_approval(
    console: ConsoleForTests, maker: Person, approver: Person, boss: Person
) -> None:
    model, name = prepare(console, maker)
    request = ask_for_it(console, maker, model)[1]["id"]
    console.ask(approver, "PUT", f"{REQUESTS}/endpoints/{request}", YES)
    address = f"{MODELS}/{model}/credential"
    for person in (maker, approver):
        assert console.ask(person, "PUT", address, {"credential": "new"})[0] == 403
    assert console.ask(boss, "PUT", address, {"credential": "new"})[0] == 204
    told = find_for_gateways(console, name)
    assert told is not None
    assert (told["only_team_id"], open_credential(told["credential_sealed"], told["base_url"])) == (None, "new")
    last = [one for one in console.read_changes(None, "provider") if one[2].get("name") == name][-1]
    assert last == ("provider.credential_replaced", None, {"name": name, "has_credential": True})
    assert console.ask(boss, "PUT", f"{MODELS}/{uuid.uuid4()}/credential", {"credential": "new"})[0] == 404


@pytest.mark.parametrize("key", ["with space", "line\nbreak", "ümlaut", "x" * 4001])
def test_a_key_that_no_header_can_carry(console: ConsoleForTests, maker: Person, key: str) -> None:
    answer = console.client.post(MODELS, json=describe(credential=key), headers=maker.headers)
    assert (answer.status_code, key in answer.text) == (422, False)


# Where it may be, and how it may be called


@pytest.mark.parametrize(
    ("address", "reason"),
    [
        ("http://models.example/v1", "https"),
        ("https://nobody.example/v1", "Nobody knows"),
        ("https://inside.example/v1", "not on the public internet"),
        ("https://both.example/v1", "not on the public internet"),
    ],
)
def test_an_address_that_we_refuse(console: ConsoleForTests, maker: Person, address: str, reason: str) -> None:
    status, refusal = console.ask(maker, "POST", MODELS, describe(base_url=address))
    assert (status, reason in refusal["detail"]) == (422, True)
    model, name = prepare(console, maker)
    assert console.ask(maker, "PUT", f"{MODELS}/{model}", describe(name=name, base_url=address))[0] == 422


def test_a_name_that_somebody_uses_already(console: ConsoleForTests, maker: Person, team_a: Team) -> None:
    """A model wins over a route. With the name of a team's route it would get that team's requests."""
    first, name = prepare(console, maker)
    second, _ = prepare(console, maker)
    route, built_in = f"route-{uuid.uuid4().hex[:8]}", f"model-{uuid.uuid4().hex[:8]}"
    with console.database.transaction("control_platform") as platform:
        platform.execute(
            """WITH added AS (INSERT INTO control.providers (name, kind, base_url)
                 VALUES (%s, 'openai_format', 'https://x.example') RETURNING id)
               INSERT INTO control.models (provider_id, alias, upstream_name, context_window)
               SELECT id, %s, 'x', 1 FROM added""",
            [f"of-{built_in}", built_in],
        )
    with console.database.transaction("control_app", team_a.id) as app:
        app.execute(
            "INSERT INTO control.routes (team_id, name, strategy) VALUES (%s, %s, 'fastest')", [team_a.id, route]
        )
    for taken in (name, route, built_in, f"of-{built_in}", "auto"):
        status, refusal = console.ask(maker, "POST", MODELS, describe(name=taken))
        assert (status, refusal["code"]) == (409, "conflict"), taken
        assert console.ask(maker, "PUT", f"{MODELS}/{second}", describe(name=taken))[0] == 409, taken
    assert console.ask(maker, "PUT", f"{MODELS}/{first}", describe(name=name))[0] == 204  # its own


def test_a_route_can_use_it_only_when_it_is_approved(
    console: ConsoleForTests, maker: Person, approver: Person, team_a: Team
) -> None:
    provider, name = prepare(console, maker)
    [model] = [one["id"] for one in find_provider(console, maker, name)["models"]]
    lead = console.add_person("lead", team_a.id, "Manager")
    route = {"name": "cheap", "strategy": "cheapest", "targets": [{"model_id": model, "weight": 1}]}
    assert console.ask(lead, "POST", f"/api/teams/{team_a.id}/routes", route)[0] == 422
    shared = route | {"name": f"shared-{uuid.uuid4().hex[:8]}"}
    assert console.ask(maker, "POST", "/api/platform/routes", shared)[0] == 422

    request = ask_for_it(console, maker, provider)[1]["id"]
    console.ask(approver, "PUT", f"{REQUESTS}/endpoints/{request}", YES)
    assert console.ask(lead, "POST", f"/api/teams/{team_a.id}/routes", route)[0] == 201
    assert console.ask(maker, "POST", "/api/platform/routes", shared)[0] == 201


# Changing it


def test_a_change_is_written_down(console: ConsoleForTests, maker: Person) -> None:
    model, name = prepare(console, maker)
    colleague = console.add_person("eve", PLATFORM, "Developer")
    changed = describe(name=f"{name}-new", upstream_name="another", supports_tools=False, supports_json_schema=True)
    assert console.ask(colleague, "PUT", f"{MODELS}/{model}", changed)[0] == 204
    shown = find_provider(console, maker, f"{name}-new")
    assert shown["preparer"] == "Eve"
    [found] = shown["models"]
    assert (found["name"], found["upstream_name"], found["supports_tools"], found["supports_json_schema"]) == (
        *(f"{name}-new", "another"),
        *(False, True),
    )
    assert len(found["prices"]) == 1  # nobody has touched the price

    dearer = changed | {"input_micro_inr_per_mtok": 6_000_000, "price_source": "https://models.example/prices"}
    assert console.ask(colleague, "PUT", f"{MODELS}/{model}", dearer)[0] == 204
    prices = find_provider(console, maker, f"{name}-new")["models"][0]["prices"]
    assert [one["input_micro_inr_per_mtok"] for one in prices] == [6_000_000, 5_000_000]
    assert prices[0]["source_url"] == "https://models.example/prices"

    action, before, after = [one for one in console.read_changes(None, "provider") if one[1]][-1]
    assert (action, before["price_source"], after["price_source"]) == (
        "provider.changed",
        "https://models.example/v1/chat/completions",
        "https://models.example/prices",
    )


def test_nobody_changes_what_somebody_decides_about(
    console: ConsoleForTests, maker: Person, approver: Person, boss: Person
) -> None:
    model, name = prepare(console, maker)
    request = ask_for_it(console, maker, model)[1]["id"]
    other = describe(name=name, base_url="https://other.example/v1")
    assert console.ask(maker, "PUT", f"{MODELS}/{model}", other)[0] == 409
    assert ask_for_it(console, boss, model)[0] == 409  # one request at a time
    assert console.ask(approver, "PUT", f"{REQUESTS}/endpoints/{request}", YES)[0] == 204
    assert console.ask(boss, "PUT", f"{MODELS}/{model}", other)[0] == 409  # what is approved stays
    assert ask_for_it(console, maker, model)[0] == 409
    told = find_for_gateways(console, name)
    assert told is not None
    assert told["base_url"] == "https://models.example/v1"


def test_only_custom_models_can_be_changed(console: ConsoleForTests, maker: Person) -> None:
    with console.database.transaction("control_platform") as platform:
        row = platform.execute(
            """INSERT INTO control.providers (name, kind, base_url)
               VALUES (%s, 'openai_format', 'https://x.example') RETURNING id""",
            [f"built-in-{uuid.uuid4().hex[:8]}"],
        ).fetchone()
    assert row is not None
    assert console.ask(maker, "PUT", f"{MODELS}/{row[0]}", describe())[0] == 404
    assert ask_for_it(console, maker, str(row[0]))[0] == 404


# Who may do what


def test_who_may_prepare_and_ask(console: ConsoleForTests, maker: Person, team_a: Team) -> None:
    model, _ = prepare(console, maker)
    viewer = console.add_person("vic", PLATFORM, "Viewer")
    outsider = console.add_person("out", team_a.id, "Admin")
    for person, expected in ((viewer, 403), (outsider, 404)):
        assert console.ask(person, "POST", MODELS, describe())[0] == expected
        assert console.ask(person, "PUT", f"{MODELS}/{model}", describe())[0] == expected
        assert ask_for_it(console, person, model)[0] == expected


def test_nobody_approves_what_they_prepared_or_asked_for(
    console: ConsoleForTests, approver: Person, boss: Person
) -> None:
    model, name = prepare(console, approver)
    request = ask_for_it(console, boss, model)[1]["id"]
    decision = f"{REQUESTS}/endpoints/{request}"
    for person in (approver, boss):  # one has prepared it, the other one has asked
        for form in (YES, {"is_approved": False, "reason": "No"}):
            status, refusal = console.ask(person, "PUT", decision, form)
            assert (status, refusal["code"]) == (409, "needs_a_second_person")
    told = find_for_gateways(console, name)
    assert told is not None
    assert told["only_team_id"] == str(PLATFORM)
    assert console.ask(console.add_person("third", PLATFORM, "Manager"), "PUT", decision, YES)[0] == 204


def test_each_kind_of_request_has_its_own_right(
    console: ConsoleForTests, maker: Person, team_a: Team, boss: Person
) -> None:
    """Whoever may only decide about caps must not open an endpoint by using the other address."""
    model, _ = prepare(console, maker)
    endpoint = ask_for_it(console, maker, model)[1]["id"]
    console.ask(boss, "PUT", f"/api/platform/teams/{team_a.id}/caps/month", {"cap_micro_inr": 5})
    lead = console.add_person("lead", team_a.id, "Manager")
    wish = {"period": "month", "cap_micro_inr": 9, "note": "More orders"}
    cap = console.ask(lead, "POST", f"/api/teams/{team_a.id}/change-requests/bigger-caps", wish)[1]["id"]

    for_caps = console.make_role(PLATFORM, "platform.settings.read", "platform.budget_caps.approve")
    for_endpoints = console.make_role(PLATFORM, "platform.settings.read", "platform.endpoints.approve")
    cap_person, endpoint_person = (console.add_person("c", PLATFORM, role) for role in (for_caps, for_endpoints))
    assert console.ask(cap_person, "PUT", f"{REQUESTS}/endpoints/{endpoint}", YES)[0] == 403
    assert console.ask(cap_person, "PUT", f"{REQUESTS}/bigger-caps/{endpoint}", YES)[0] == 404
    assert console.ask(endpoint_person, "PUT", f"{REQUESTS}/bigger-caps/{cap}", YES)[0] == 403
    assert console.ask(endpoint_person, "PUT", f"{REQUESTS}/endpoints/{cap}", YES)[0] == 404
    assert console.ask(cap_person, "PUT", f"{REQUESTS}/bigger-caps/{cap}", YES)[0] == 204
    assert console.ask(endpoint_person, "PUT", f"{REQUESTS}/endpoints/{endpoint}", YES)[0] == 204


def test_withdrawing_a_request(console: ConsoleForTests, maker: Person, boss: Person, team_a: Team) -> None:
    model, name = prepare(console, maker)
    request = ask_for_it(console, maker, model)[1]["id"]
    assert console.ask(boss, "DELETE", f"{REQUESTS}/{request}")[0] == 403
    # The Platform team is a team too. But this concerns all teams, so it belongs into the platform's own audit log.
    assert console.ask(maker, "DELETE", f"/api/teams/{PLATFORM}/change-requests/{request}")[0] == 404
    assert console.ask(maker, "DELETE", f"{REQUESTS}/{request}")[0] == 204
    assert console.read_log(None)[-1] == (str(maker.id), "request.withdrawn")
    assert find_for_gateways(console, name) is not None  # it can still be tried
    assert ask_for_it(console, maker, model)[0] == 201

    # Nobody of the platform takes back what a team has asked for, not even its own admin.
    console.ask(boss, "PUT", f"/api/platform/teams/{team_a.id}/caps/month", {"cap_micro_inr": 5})
    console.add_member(team_a.id, boss, "Admin")
    wish = {"period": "month", "cap_micro_inr": 9, "note": "More orders"}
    cap = console.ask(boss, "POST", f"/api/teams/{team_a.id}/change-requests/bigger-caps", wish)[1]["id"]
    assert console.ask(boss, "DELETE", f"{REQUESTS}/{cap}")[0] == 404
    assert console.ask(boss, "DELETE", f"/api/teams/{team_a.id}/change-requests/{cap}")[0] == 204


# The database checks it once more


def test_the_database_hides_what_is_being_prepared(console: ConsoleForTests, maker: Person, team_a: Team) -> None:
    _, name = prepare(console, maker)
    for team, expected in ((team_a.id, 0), (PLATFORM, 1)):
        with console.database.transaction("control_app", team) as app:
            row = app.execute("SELECT count(*) FROM control.providers WHERE name = %s", [name]).fetchone()
        assert row == (expected,)


def test_what_was_not_prepared_cannot_be_approved(database: Database, console: ConsoleForTests, maker: Person) -> None:
    """A built-in provider is never one of the two halves."""
    del console
    add = "INSERT INTO control.providers (name, kind, base_url, approved_by) VALUES (%s, 'openai_format', 'x', %s)"
    with pytest.raises(CheckViolation), database.transaction("control_platform", PLATFORM, maker.id) as platform:
        platform.execute(add, [f"built-in-{uuid.uuid4().hex[:8]}", maker.id])


def test_the_database_wants_a_second_person_too(database: Database, console: ConsoleForTests, maker: Person) -> None:
    model, _ = prepare(console, maker)
    with pytest.raises(CheckViolation), database.transaction("control_platform", PLATFORM, maker.id) as platform:
        platform.execute("UPDATE control.providers SET approved_by = prepared_by WHERE id = %s", [model])
    with pytest.raises(CheckViolation), database.transaction("control_platform", PLATFORM, maker.id) as platform:
        platform.execute("UPDATE control.providers SET prepared_by = NULL WHERE id = %s", [model])


ASK = """INSERT INTO control.change_requests (team_id, kind, subject, proposal, note, requested_by)
         VALUES (%s, %s, %s, %s, 'Please', %s)"""
# Complete, as our code writes them: they stay in the database, and other tests read the list of all of them.
CAP = BiggerCap(period="month", from_micro_inr=1, to_micro_inr=2).model_dump_json()
ENDPOINT = NewEndpoint.model_validate(
    describe() | {"provider_id": uuid.uuid4(), "price_source": "Invented"}
).model_dump_json()


def test_nobody_asks_for_what_is_not_theirs_to_ask(
    database: Database, console: ConsoleForTests, maker: Person, boss: Person, team_a: Team
) -> None:
    """A team cannot ask for an endpoint, and the platform not in the name of a team or of somebody else."""
    subject = uuid.uuid4().hex
    refused: list[tuple[str, uuid.UUID, list[object]]] = [
        ("control_app", team_a.id, [team_a.id, "endpoint", subject, ENDPOINT, maker.id]),
        ("control_platform", PLATFORM, [PLATFORM, "budget_cap", subject, CAP, maker.id]),
        ("control_platform", PLATFORM, [team_a.id, "endpoint", subject, ENDPOINT, maker.id]),
        ("control_platform", PLATFORM, [PLATFORM, "endpoint", subject, ENDPOINT, boss.id]),
    ]
    for user, team, values in refused:
        with pytest.raises(InsufficientPrivilege), database.transaction(user, team, maker.id) as connection:
            connection.execute(ASK, values)
    with database.transaction("control_platform", PLATFORM, maker.id) as platform:
        platform.execute(ASK, [PLATFORM, "endpoint", subject, ENDPOINT, maker.id])

    def withdraw(person: uuid.UUID) -> psycopg.Cursor[Any]:
        with database.transaction("control_platform", PLATFORM, person) as platform:
            return platform.execute(
                "UPDATE control.change_requests SET status = 'withdrawn', decided_at = now() WHERE subject = %s",
                [subject],
            )

    with pytest.raises(InsufficientPrivilege):
        withdraw(boss.id)
    assert withdraw(maker.id).rowcount == 1

    # What somebody asked for as a member of a team can only be taken back there.
    with database.transaction("control_app", team_a.id, maker.id) as app:
        app.execute(ASK, [team_a.id, "budget_cap", subject, CAP, maker.id])
    with pytest.raises(InsufficientPrivilege):
        withdraw(maker.id)


def test_every_name_of_the_tests_is_known() -> None:
    """A mistyped name would be refused as unknown, and a test for something else would look good."""
    assert {"models.example", "other.example", "inside.example", "both.example"} == set(NAMES)
