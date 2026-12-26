"""Provider accounts: a team adds one, a second person approves it, and nobody else can use or change it."""

import base64
import json
import uuid
from decimal import Decimal
from typing import Any

import pytest
from control_plane.database.connection import connect
from control_plane.domain.sealing import read_key
from control_plane.services.catalog import read_known_providers
from control_plane.services.gateway_settings import GatewaySettings
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from psycopg.errors import CheckViolation, InsufficientPrivilege

from .console import NAMES, PLATFORM, ConsoleForTests, Person
from .teams import Team
from .throwaway_server import ENCRYPTION_KEY, Database, make_settings

REQUESTS = "/api/platform/change-requests"
YES = {"is_approved": True}
SECRET = "sk-invented-and-secret"  # noqa: S105


@pytest.fixture
def admin(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("ann", team_a.id, "Admin")


@pytest.fixture
def approver(console: ConsoleForTests) -> Person:
    return console.add_person("mina", PLATFORM, "Manager")


@pytest.fixture
def boss(console: ConsoleForTests) -> Person:
    return console.add_person("boss", PLATFORM, "Admin")


def of(team: Team | uuid.UUID) -> str:
    return f"/api/teams/{team.id if isinstance(team, Team) else team}/provider-accounts"


def describe(**changes: object) -> dict[str, object]:
    """What somebody types in. Every name is new, because accounts are never deleted."""
    return {
        **{"name": f"own-{uuid.uuid4().hex[:8]}", "base_url": "https://models.example/v1/chat/completions"},
        **{"credential": SECRET, "headers": {"X-Workspace": "secret-too"}},
    } | changes


def describe_model(**changes: object) -> dict[str, object]:
    return {
        **{"name": "llama-3.3:70b", "upstream_name": "llama-of-our-own", "context_window": 8192},
        **{"supports_tools": True, "supports_json_schema": False},
        **{"input_micro_inr_per_mtok": 5_000_000, "output_micro_inr_per_mtok": 7_000_000},
    } | changes


def add(console: ConsoleForTests, person: Person, team: Team | uuid.UUID, **changes: object) -> dict[str, Any]:
    """An account with one model of its own. Return it as its team sees it."""
    status, made = console.ask(person, "POST", of(team), describe(**changes))
    assert status == 201, made
    status, model = console.ask(person, "POST", f"{of(team)}/{made['id']}/models", describe_model())
    assert status == 201, model
    return find(console, person, team, made["id"])


def find(console: ConsoleForTests, person: Person, team: Team | uuid.UUID, account: str) -> dict[str, Any]:
    status, accounts = console.ask(person, "GET", of(team))
    assert status == 200
    found: dict[str, Any] = next(one for one in accounts if one["id"] == account)
    return found


def ask_for_it(console: ConsoleForTests, person: Person, team: Team | uuid.UUID, account: str) -> str:
    """Return where somebody decides about it."""
    status, made = console.ask(person, "POST", f"{of(team)}/{account}/approval", {"note": "Cheaper for summaries"})
    assert status == 201, made
    return f"{REQUESTS}/endpoints/{made['id']}"


def add_approved(console: ConsoleForTests, admin: Person, team: Team, approver: Person) -> dict[str, Any]:
    account = add(console, admin, team)
    assert console.ask(approver, "PUT", ask_for_it(console, admin, team, account["id"]), YES)[0] == 204
    return find(console, admin, team, account["id"])


def read_settings(console: ConsoleForTests) -> dict[str, Any]:
    """What the gateways are told."""

    async def read() -> bytes:
        connections = connect(make_settings(console.database))
        try:
            return (await GatewaySettings(connections.snapshot).get_newest()).document
        finally:
            await connections.close()

    assert console.client.portal is not None
    settings: dict[str, Any] = json.loads(console.client.portal.call(read))
    return settings


def find_for_gateways(console: ConsoleForTests, name: str) -> dict[str, Any] | None:
    return next((one for one in read_settings(console)["providers"] if one["name"] == name), None)


def list_models(console: ConsoleForTests, person: Person, team: Team | uuid.UUID) -> dict[str, bool]:
    """The models that a team knows, and whether this person may use them."""
    status, models = console.ask(person, "GET", f"/api/teams/{team.id if isinstance(team, Team) else team}/models")
    assert status == 200
    return {one["name"]: one["is_mine"] for one in models}


def open_sealed(sealed: str, address: str) -> str:
    """As the gateway does it in Go."""
    content = base64.b64decode(sealed.partition(".")[2])
    key = AESGCM(read_key(ENCRYPTION_KEY))
    return key.decrypt(content[:12], content[12:], f"tomato-credential-1\n{address}".encode()).decode()


# From the first line to the first request


def test_a_team_adds_an_account_of_a_provider_we_know(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team, team_b: Team
) -> None:
    neighbour = console.add_person("bob", team_b.id, "Admin")
    form = describe(vendor="openai", base_url="https://api.openai.com/v1", headers=None)
    form["known_models"] = ["gpt-6-luna", "text-embedding-3-small"]
    status, made = console.ask(admin, "POST", of(team_a), form)
    assert status == 201, made
    account = find(console, admin, team_a, made["id"])
    name, slug = account["name"], console.ask(admin, "GET", f"/api/teams/{team_a.id}")[1]["team"]["slug"]
    assert name == f"{slug}-{form['name']}"
    luna, embedding = account["models"]
    assert (luna["name"], embedding["name"]) == (f"{name}/gpt-6-luna", f"{name}/text-embedding-3-small")
    assert (luna["kind"], embedding["kind"]) == ("chat", "embedding")
    assert luna["prices"][0]["input_micro_inr_per_mtok"] == 9_236_590  # 0.1 dollars at 92.3659 rupees

    # Nobody can use it yet. Not even a gateway hears of it.
    assert (account["is_approved"], list_models(console, admin, team_a)[luna["name"]]) == (False, False)
    assert find_for_gateways(console, name) is None

    decision = ask_for_it(console, admin, team_a, account["id"])
    waiting = next(one for one in console.ask(approver, "GET", REQUESTS)[1] if decision.endswith(one["id"]))
    assert (waiting["team_id"], waiting["requester"]) == (str(team_a.id), "Ann")
    assert (waiting["proposal"]["vendor"], len(waiting["proposal"]["models"])) == ("openai", 2)
    assert Decimal(waiting["proposal"]["models"][0]["usd_inr_rate"]) == Decimal("92.3659")
    luna = next(one for one in waiting["proposal"]["models"] if one["upstream_name"] == "gpt-6-luna")
    assert luna["cache_read_micro_inr_per_mtok"] * 10 == luna["input_micro_inr_per_mtok"]
    assert console.ask(approver, "PUT", decision, YES)[0] == 204

    assert list_models(console, admin, team_a)[luna["name"]] is True
    assert luna["name"] not in list_models(console, neighbour, team_b)
    assert luna["name"] not in list_models(console, approver, PLATFORM)
    told = find_for_gateways(console, name)
    assert told is not None
    assert (told["format"], told["data_level"], told["is_custom"]) == ("openai_format", "internal", True)
    kinds = {one["name"]: one["kind"] for one in read_settings(console)["models"]}
    assert (kinds[luna["name"]], kinds[embedding["name"]]) == ("chat", "embedding")

    log = [action for person, action in console.read_log(team_a.id) if person in {str(admin.id), str(approver.id)}]
    assert log == ["provider.prepared", "model.prepared", "model.prepared", "request.created", "request.approved"]


def test_the_platform_team_tries_its_own_and_then_everybody_has_it(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team
) -> None:
    maker = console.add_person("dev", PLATFORM, "Developer")
    account = add(console, maker, PLATFORM)
    model = account["models"][0]["name"]
    assert model == f"{account['name']}/llama-3.3:70b"
    assert list_models(console, maker, PLATFORM)[model] is True
    assert find_for_gateways(console, account["name"]) is not None
    assert model not in list_models(console, admin, team_a)
    assert console.ask(approver, "PUT", ask_for_it(console, maker, PLATFORM, account["id"]), YES)[0] == 204
    assert list_models(console, admin, team_a)[model] is True


def test_a_refused_one_can_be_repaired(console: ConsoleForTests, admin: Person, approver: Person, team_a: Team) -> None:
    account = add(console, admin, team_a)
    decision = ask_for_it(console, admin, team_a, account["id"])
    assert console.ask(approver, "PUT", decision, {"is_approved": False})[0] == 422  # nobody would know why
    assert console.ask(approver, "PUT", decision, {"is_approved": False, "reason": "Too slow"})[0] == 204
    refused = find(console, admin, team_a, account["id"])
    assert (refused["enabled"], refused["models"][0]["enabled"], refused["is_approved"]) == (False, False, False)

    here = f"{of(team_a)}/{account['id']}"
    quicker = describe_model(upstream_name="quicker", input_micro_inr_per_mtok=9)
    assert console.ask(admin, "PUT", f"{here}/models/{account['models'][0]['id']}", quicker)[0] == 204
    [(_, before, after)] = [one for one in console.read_changes(team_a.id, "model") if one[0] == "model.changed"]
    assert (before["upstream_name"], after["upstream_name"]) == ("llama-of-our-own", "quicker")
    changed = {"base_url": "https://models.example/v2", "credential": SECRET, "headers": {}}
    assert console.ask(admin, "PUT", here, changed)[0] == 204
    repaired = find(console, admin, team_a, account["id"])
    assert (repaired["enabled"], repaired["base_url"]) == (True, "https://models.example/v2")
    [model] = repaired["models"]
    assert (model["enabled"], model["upstream_name"]) == (True, "quicker")
    assert [one["input_micro_inr_per_mtok"] for one in model["prices"]] == [9, 5_000_000]
    assert console.ask(approver, "PUT", ask_for_it(console, admin, team_a, account["id"]), YES)[0] == 204


def test_nothing_changes_while_somebody_decides(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team
) -> None:
    """Otherwise they would approve something else than what they have read."""
    account = add(console, admin, team_a)
    here, [model] = f"{of(team_a)}/{account['id']}", account["models"]
    decision = ask_for_it(console, admin, team_a, account["id"])
    same: dict[str, object] = {"base_url": "https://models.example/v1"}
    for path, form in (("", same), (f"/models/{model['id']}", describe_model())):
        status, refusal = console.ask(admin, "PUT", here + path, form)
        assert (status, "Withdraw that request first" in refusal["detail"]) == (409, True), path
    assert console.ask(approver, "PUT", decision, {"is_approved": False, "reason": "Too slow"})[0] == 204
    assert console.ask(admin, "PUT", here, same)[0] == 204


# What is approved stays


def test_what_is_approved_stays_and_a_new_model_waits(
    console: ConsoleForTests, admin: Person, approver: Person, boss: Person, team_a: Team
) -> None:
    account = add_approved(console, admin, team_a, approver)
    here, [model] = f"{of(team_a)}/{account['id']}", account["models"]
    assert console.ask(admin, "PUT", here, {"base_url": "https://other.example/v1", "credential": "x"})[0] == 409
    assert console.ask(admin, "PUT", f"{here}/models/{model['id']}", describe_model())[0] == 409
    price = {"input_micro_inr_per_mtok": 0, "output_micro_inr_per_mtok": 0, "source_url": "https://models.example"}
    assert console.ask(admin, "POST", f"/api/platform/models/{model['id']}/prices", price)[0] == 404
    assert console.ask(boss, "POST", f"/api/platform/models/{model['id']}/prices", price)[0] == 204

    assert console.ask(admin, "POST", f"{here}/models", describe_model(name="second"))[0] == 201
    mine = list_models(console, admin, team_a)
    assert (mine[model["name"]], mine[f"{account['name']}/second"]) == (True, False)
    decision = ask_for_it(console, admin, team_a, account["id"])
    asked = next(one for one in console.ask(admin, "GET", f"/api/teams/{team_a.id}/change-requests")[1])
    assert [one["name"] for one in asked["proposal"]["models"]] == [f"{account['name']}/second"]
    assert console.ask(admin, "POST", f"{here}/models", describe_model(name="third"))[0] == 409  # somebody decides
    assert console.ask(approver, "PUT", decision, YES)[0] == 204
    assert list_models(console, admin, team_a)[f"{account['name']}/second"] is True
    status, refusal = console.ask(admin, "POST", f"{here}/approval", {"note": "Again"})
    assert (status, "approved already" in refusal["detail"]) == (409, True)


def test_the_admin_looks_after_it(console: ConsoleForTests, admin: Person, approver: Person, team_a: Team) -> None:
    account = add_approved(console, admin, team_a, approver)
    here, [model] = f"{of(team_a)}/{account['id']}", account["models"]
    lead = console.add_person("lead", team_a.id, "Manager")  # may prepare, but not switch what others use
    off, new_key = {"enabled": False}, {"credential": "new"}
    for path, form in (("switch", off), ("secrets", new_key), (f"models/{model['id']}/switch", off)):
        assert console.ask(lead, "PUT", f"{here}/{path}", form)[0] == 403

    assert console.ask(admin, "PUT", f"{here}/secrets", new_key)[0] == 204
    told = find_for_gateways(console, account["name"])
    assert told is not None
    assert open_sealed(told["credential_sealed"], told["base_url"]) == "new"
    assert json.loads(open_sealed(told["headers_sealed"], told["base_url"])) == {"X-Workspace": "secret-too"}
    judged = {"enabled": True, "quality": 0.7, "is_slow": True}
    assert console.ask(admin, "PUT", f"{here}/models/{model['id']}/switch", judged)[0] == 204
    seen = find(console, admin, team_a, account["id"])["models"][0]
    assert (seen["quality"], seen["is_slow"]) == (0.7, True)
    listed = console.ask(admin, "GET", f"/api/teams/{team_a.id}/models")[1]
    assert [one["is_slow"] for one in listed if one["id"] == model["id"]] == [True]
    assert console.ask(admin, "PUT", f"{here}/switch", off)[0] == 204
    assert find_for_gateways(console, account["name"]) is None


def test_the_platform_takes_the_approval_back(
    console: ConsoleForTests, admin: Person, approver: Person, boss: Person, team_a: Team, team_b: Team
) -> None:
    account = add_approved(console, admin, team_a, approver)
    there = f"/api/platform/teams/{team_a.id}/provider-accounts/{account['id']}"
    assert console.ask(approver, "DELETE", f"{there}/approval")[0] == 403
    elsewhere = there.replace(str(team_a.id), str(team_b.id))
    assert console.ask(boss, "DELETE", f"{elsewhere}/approval")[0] == 404
    assert console.ask(boss, "PUT", f"{elsewhere}/data-level", {"data_level": "restricted"})[0] == 404
    assert console.ask(boss, "PUT", f"{there}/data-level", {"data_level": "confidential"})[0] == 204
    assert find(console, admin, team_a, account["id"])["data_level"] == "confidential"
    assert console.ask(boss, "DELETE", f"{there}/approval")[0] == 204
    did = [action for person, action in console.read_log(team_a.id) if person == str(boss.id)]
    assert did == ["provider.changed", "provider.approval_taken_back"]  # in the log of the team that it concerns
    assert find_for_gateways(console, account["name"]) is None
    assert console.ask(admin, "PUT", f"{of(team_a)}/{account['id']}/switch", {"enabled": True})[0] == 204
    assert list_models(console, admin, team_a)[account["models"][0]["name"]] is False
    assert console.ask(boss, "DELETE", f"{there}/approval")[0] == 409
    assert console.ask(approver, "PUT", ask_for_it(console, admin, team_a, account["id"]), YES)[0] == 204
    assert list_models(console, admin, team_a)[account["models"][0]["name"]] is True


# Its key


def test_the_key_opens_only_for_its_address_and_is_never_shown(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team
) -> None:
    account = add_approved(console, admin, team_a, approver)
    told = find_for_gateways(console, account["name"])
    assert told is not None
    assert open_sealed(told["credential_sealed"], "https://models.example/v1") == SECRET
    with pytest.raises(InvalidTag):
        open_sealed(told["credential_sealed"], "https://other.example/v1")
    assert (account["has_credential"], account["header_names"]) == (True, ["X-Workspace"])
    for person, address in (
        *((admin, of(team_a)), (admin, f"/api/teams/{team_a.id}/audit-log"), (admin, f"/api/teams/{team_a.id}/models")),
        *((approver, "/api/platform/provider-accounts"), (approver, REQUESTS)),
    ):
        answer = console.client.get(address, headers=person.headers)
        assert (answer.status_code, SECRET in answer.text, "secret-too" in answer.text) == (200, False, False), address


def test_the_key_does_not_move_to_another_address(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team
) -> None:
    """Otherwise somebody could change the address to a server of their own, and read our key there."""
    account = add(console, admin, team_a)
    here = f"{of(team_a)}/{account['id']}"
    same: dict[str, object] = {"base_url": "https://models.example/v1"}
    moved: dict[str, object] = {"base_url": "https://other.example/v1"}
    assert console.ask(admin, "PUT", here, same)[0] == 204
    for incomplete in (moved, moved | {"credential": "new"}, moved | {"headers": {}}):
        status, refusal = console.ask(admin, "PUT", here, incomplete)
        assert (status, "again" in refusal["detail"]) == (422, True)
    assert console.ask(admin, "PUT", here, moved | {"credential": "", "headers": {}})[0] == 204

    # A new key is sealed for the address that came with it.
    third: dict[str, object] = {"base_url": "https://models.example/v3", "credential": "new"}
    assert console.ask(admin, "PUT", here, third)[0] == 204
    assert console.ask(approver, "PUT", ask_for_it(console, admin, team_a, account["id"]), YES)[0] == 204
    told = find_for_gateways(console, account["name"])
    assert told is not None
    assert open_sealed(told["credential_sealed"], "https://models.example/v3") == "new"


@pytest.mark.parametrize("key", ["with space", "line\nbreak", "ümlaut", "x" * 4001])
def test_a_key_that_no_header_can_carry(console: ConsoleForTests, admin: Person, team_a: Team, key: str) -> None:
    answer = console.client.post(of(team_a), json=describe(credential=key), headers=admin.headers)
    assert (answer.status_code, key in answer.text) == (422, False)


# Where it may lead, and how it may be called


@pytest.mark.parametrize(
    ("address", "reason"),
    [
        ("http://models.example/v1", "https"),
        ("https://nobody.example/v1", "Nobody knows"),
        ("https://inside.example/v1", "not on the public internet"),
        ("https://both.example/v1", "not on the public internet"),
    ],
)
def test_an_address_that_we_refuse(
    console: ConsoleForTests, admin: Person, team_a: Team, address: str, reason: str
) -> None:
    status, refusal = console.ask(admin, "POST", of(team_a), describe(base_url=address))
    assert (status, reason in refusal["detail"]) == (422, True)
    account = add(console, admin, team_a)
    changed = {"base_url": address, "credential": "x", "headers": {}}
    assert console.ask(admin, "PUT", f"{of(team_a)}/{account['id']}", changed)[0] == 422


def test_names_that_somebody_has_already(console: ConsoleForTests, admin: Person, boss: Person, team_a: Team) -> None:
    account = add(console, admin, team_a)
    status, refusal = console.ask(admin, "POST", of(team_a), describe(name=account["name"]))
    assert (status, refusal["code"]) == (409, "conflict")
    here = f"{of(team_a)}/{account['id']}/models"
    assert console.ask(admin, "POST", here, describe_model())[0] == 409
    # "team/route" and "account/model" must not mean two things.
    slug = console.ask(admin, "GET", f"/api/teams/{team_a.id}")[1]["team"]["slug"]
    assert console.ask(boss, "POST", of(PLATFORM), describe(name=slug))[0] == 409
    team = {"slug": account["name"], "name": "The same"}
    assert console.ask(boss, "POST", "/api/platform/teams", team)[0] == 409


def test_a_provider_or_model_that_the_list_does_not_have(console: ConsoleForTests, admin: Person, team_a: Team) -> None:
    assert console.ask(admin, "POST", of(team_a), describe(vendor="nobody"))[0] == 422
    assert console.ask(admin, "POST", of(team_a), describe(vendor="openai", known_models=["gpt-0"]))[0] == 422
    account = add(console, admin, team_a, vendor="openai")
    here = f"{of(team_a)}/{account['id']}/known-models"
    assert console.ask(admin, "POST", here, {"names": ["gpt-6-luna"]})[0] == 204
    assert console.ask(admin, "POST", here, {"names": ["gpt-6-luna"]})[0] == 409
    assert len(find(console, admin, team_a, account["id"])["models"]) == 2


def test_the_list_that_the_console_offers(console: ConsoleForTests, admin: Person, team_a: Team) -> None:
    status, known = console.ask(admin, "GET", f"/api/teams/{team_a.id}/known-providers")
    assert (status, known["usd_inr_rate"]) == (200, "92.3659")
    assert {"openai", "anthropic", "gemini"} <= {vendor["id"] for vendor in known["vendors"]}
    for vendor in read_known_providers().vendors:
        names = [model.name for model in vendor.models]
        assert len(set(names)) == len(names), vendor.id
        assert vendor.base_url.startswith("https://"), vendor.id


# Who may do what


def test_another_team_cannot_reach_it(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team, team_b: Team
) -> None:
    account = add(console, admin, team_a)
    bob = console.add_person("bob", team_b.id, "Admin")
    assert [one for one in console.ask(bob, "GET", of(team_b))[1] if one["id"] == account["id"]] == []
    model = account["models"][0]["id"]
    for method, path, form in (
        ("PUT", "", {"base_url": "https://models.example/v1"}),
        ("PUT", "/switch", {"enabled": False}),
        ("PUT", "/secrets", {"credential": "mine"}),
        ("POST", "/approval", {"note": "Mine"}),
        ("POST", "/models", describe_model(name="mine")),
        ("POST", "/known-models", {"names": ["gpt-6-luna"]}),
        ("PUT", f"/models/{model}", describe_model()),
        ("PUT", f"/models/{model}/switch", {"enabled": False}),
    ):
        for team in (team_a, team_b):  # with the right team in the address, and with their own
            status, _ = console.ask(bob, method, f"{of(team)}/{account['id']}{path}", form)
            assert status == 404, (method, path)
    # An account of one's own does not open the models of others.
    own = add(console, bob, team_b)
    assert console.ask(bob, "PUT", f"{of(team_b)}/{own['id']}/models/{model}/switch", {"enabled": False})[0] == 404


def test_nobody_approves_what_they_prepared_or_asked_for(
    console: ConsoleForTests, approver: Person, boss: Person
) -> None:
    account = add(console, approver, PLATFORM)
    decision = ask_for_it(console, boss, PLATFORM, account["id"])
    for person in (approver, boss):  # one has prepared it, the other one has asked
        for form in (YES, {"is_approved": False, "reason": "No"}):
            status, refusal = console.ask(person, "PUT", decision, form)
            assert (status, refusal["code"]) == (409, "needs_a_second_person")
    assert find(console, boss, PLATFORM, account["id"])["is_approved"] is False
    assert console.ask(console.add_person("third", PLATFORM, "Manager"), "PUT", decision, YES)[0] == 204


def test_whoever_changes_it_has_prepared_it_too(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team
) -> None:
    """Otherwise one writes something harmless, and the other one changes it and approves it alone."""
    account = add(console, admin, team_a)
    console.add_member(team_a.id, approver, "Admin")
    changed = {"base_url": "https://models.example/v1", "data_level": "public"}
    assert console.ask(approver, "PUT", f"{of(team_a)}/{account['id']}", changed)[0] == 204
    status, refusal = console.ask(approver, "PUT", ask_for_it(console, admin, team_a, account["id"]), YES)
    assert (status, refusal["code"]) == (409, "needs_a_second_person")


def test_each_right_opens_only_its_own_door(console: ConsoleForTests, admin: Person, team_a: Team) -> None:
    viewer = console.add_person("viv", team_a.id, "Viewer")
    assert console.ask(viewer, "GET", of(team_a))[0] == 200
    assert console.ask(viewer, "POST", of(team_a), describe())[0] == 403

    decision = ask_for_it(console, admin, team_a, add(console, admin, team_a)["id"])
    caps, accounts = (
        console.add_person("p", PLATFORM, console.make_role(PLATFORM, f"platform.{right}.approve"))
        for right in ("budget_caps", "endpoints")
    )
    assert console.ask(caps, "PUT", decision, YES)[0] == 403
    # And not at the door for another kind of request.
    assert console.ask(caps, "PUT", decision.replace("/endpoints/", "/bigger-caps/"), YES)[0] == 404
    assert console.ask(accounts, "PUT", decision, YES)[0] == 204


def test_a_route_of_all_teams_has_only_what_is_approved(
    console: ConsoleForTests, approver: Person, boss: Person
) -> None:
    account = add(console, boss, PLATFORM)
    targets = [{"model_id": account["models"][0]["id"]}]
    route = {"name": f"r-{uuid.uuid4().hex[:8]}", "strategy": "fastest", "targets": targets}
    assert console.ask(boss, "POST", "/api/platform/routes", route)[0] == 422
    assert console.ask(approver, "PUT", ask_for_it(console, boss, PLATFORM, account["id"]), YES)[0] == 204
    assert console.ask(boss, "POST", "/api/platform/routes", route)[0] == 201


def test_the_database_keeps_the_rules_too(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team, team_b: Team
) -> None:
    """If our code forgot one of them."""
    waiting, approved = add(console, admin, team_a)["id"], add_approved(console, admin, team_a, approver)
    price = """INSERT INTO control.model_prices (
      model_id, input_micro_inr_per_mtok, output_micro_inr_per_mtok, source_url, effective_from
    ) VALUES (%s, 0, 0, 'x', now())"""
    model = approved["models"][0]["id"]
    for error, statement, values in (
        (
            InsufficientPrivilege,
            "UPDATE control.providers SET approved_by = %s WHERE id = %s",
            [admin.id, waiting],
        ),
        (InsufficientPrivilege, "UPDATE control.models SET approved_by = %s WHERE id = %s", [admin.id, model]),
        (InsufficientPrivilege, "SELECT credential_ciphertext FROM control.providers WHERE id = %s", [waiting]),
        (InsufficientPrivilege, price, [model]),
        (CheckViolation, "UPDATE control.providers SET base_url = 'https://x' WHERE id = %s", [approved["id"]]),
        (CheckViolation, "UPDATE control.providers SET data_level = 'restricted' WHERE id = %s", [approved["id"]]),
        (CheckViolation, "UPDATE control.models SET upstream_name = 'x' WHERE id = %s", [model]),
    ):
        with pytest.raises(error), console.database.transaction("control_app", team_a.id) as app:
            app.execute(statement, values)
    with console.database.transaction("control_app", team_b.id) as app:
        change = app.execute("UPDATE control.providers SET enabled = false WHERE id = %s", [approved["id"]])
        assert change.rowcount == 0


def test_a_private_address_only_where_we_develop(console: ConsoleForTests) -> None:
    assert make_settings(console.database).allow_private_urls is False
    assert "inside.example" in NAMES


# Web services that are no models


def describe_call(**changes: object) -> dict[str, object]:
    return {
        **{"name": "search", "kind": "service", "upstream_name": "POST /search", "context_window": 1},
        **{"input_micro_inr_per_mtok": 0, "output_micro_inr_per_mtok": 0, "call_micro_inr": 250_000},
    } | changes


def test_a_web_service_is_approved_and_given_like_a_model(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team, team_b: Team
) -> None:
    form = describe(format="web_service", base_url="https://models.example")
    account = console.ask(admin, "POST", of(team_a), form)[1]["id"]
    models = f"{of(team_a)}/{account}/models"
    status, call = console.ask(admin, "POST", models, describe_call())
    assert status == 201, call

    decision = ask_for_it(console, admin, team_a, account)
    waiting = next(one for one in console.ask(approver, "GET", REQUESTS)[1] if decision.endswith(one["id"]))
    [shown] = waiting["proposal"]["models"]
    assert (shown["upstream_name"], shown["call_micro_inr"]) == ("POST /search", 250_000)
    assert console.ask(approver, "PUT", decision, YES)[0] == 204

    name = find(console, admin, team_a, account)["name"] + "/search"
    told = next(one for one in read_settings(console)["models"] if one["name"] == name)
    assert (told["kind"], told["upstream_name"], told["call_price"]) == ("service", "POST /search", 250_000)
    neighbour = console.add_person("bob", team_b.id, "Admin")
    assert list_models(console, admin, team_a)[name] is True
    assert name not in list_models(console, neighbour, team_b)

    # It cannot be in a route: the call would be sent twice if the first service fails.
    route = {"name": "calls", "strategy": "in_order", "targets": [{"model_id": call["id"], "weight": 1}]}
    status, refusal = console.ask(admin, "POST", f"/api/teams/{team_a.id}/routes", route)
    assert (status, "web service" in refusal["detail"]) == (422, True), refusal


def test_calls_and_models_are_not_mixed(
    console: ConsoleForTests, database: Database, admin: Person, team_a: Team
) -> None:
    service = console.ask(admin, "POST", of(team_a), describe(format="web_service"))[1]["id"]
    server = console.ask(admin, "POST", of(team_a), describe())[1]["id"]
    for account, wish in (
        (service, describe_model()),
        (server, describe_call()),
        (server, describe_model(call_micro_inr=1)),
        (service, describe_call(upstream_name="/search")),
        (service, describe_call(upstream_name="POST search")),
        (service, describe_call(upstream_name="POST /search?key=1")),
        (service, describe_call(upstream_name="CONNECT /search")),
    ):
        status, refusal = console.ask(admin, "POST", f"{of(team_a)}/{account}/models", wish)
        assert status == 422, (wish, refusal)
    assert console.ask(admin, "POST", f"{of(team_a)}/{service}/models", describe_call())[0] == 201
    assert console.ask(admin, "PUT", f"{of(team_a)}/{service}", describe(format="anthropic"))[0] == 422

    with pytest.raises(CheckViolation), database.transaction("control_platform") as platform:
        platform.execute("UPDATE control.models SET upstream_name = 'GET it' WHERE provider_id = %s", [service])
