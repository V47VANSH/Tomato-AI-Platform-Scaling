"""Tool servers: a team chooses tools, a second person approves them, and access lists say who gets them."""

import json
import uuid
from typing import Any

import pytest

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team
from .test_provider_accounts import SECRET, open_sealed, read_settings

YES = {"is_approved": True}
URL = "https://models.example/mcp"


@pytest.fixture
def admin(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("ann", team_a.id, "Admin")


@pytest.fixture
def approver(console: ConsoleForTests) -> Person:
    return console.add_person("mina", PLATFORM, "Manager")


def of(team: Team) -> str:
    return f"/api/teams/{team.id}/tool-servers"


def add(console: ConsoleForTests, person: Person, team: Team, *tools: dict[str, Any]) -> dict[str, Any]:
    """A server with these tools. They are all off."""
    form = {"name": f"own-{uuid.uuid4().hex[:8]}", "url": URL, "credential": SECRET, "headers": {"X-Shop": "7"}}
    status, made = console.ask(person, "POST", of(team), form)
    assert status == 201, made
    console.tool_gateway.say(*tools or [{"name": "find_order"}, {"name": "cancel_order", "effect": "destroy"}])
    assert console.ask(person, "POST", f"{of(team)}/{made['id']}/look")[0] == 200
    return find(console, person, team, made["id"])


def find(console: ConsoleForTests, person: Person, team: Team, server: str) -> dict[str, Any]:
    status, servers = console.ask(person, "GET", of(team))
    assert status == 200, servers
    found: dict[str, Any] = next(one for one in servers if one["id"] == server)
    return found


def mark(
    console: ConsoleForTests, person: Person, team: Team, server: dict[str, Any], number: int, **marks: object
) -> None:
    tool = server["tools"][number]
    form = {name: tool[name] for name in ("effect", "needs_approval", "own_description")} | {"enabled": True} | marks
    status, answer = console.ask(person, "PUT", f"{of(team)}/{server['id']}/tools/{tool['id']}", form)
    assert status == 204, answer


def ask_for_it(console: ConsoleForTests, person: Person, team: Team, server: dict[str, Any]) -> str:
    """Return where somebody decides about it."""
    status, made = console.ask(person, "POST", f"{of(team)}/{server['id']}/approval", {"note": "For refunds"})
    assert status == 201, made
    return f"/api/platform/change-requests/tools/{made['id']}"


def add_approved(console: ConsoleForTests, admin: Person, team: Team, approver: Person) -> dict[str, Any]:
    server = add(console, admin, team)
    for number in range(2):
        mark(console, admin, team, server, number)
    status, answer = console.ask(approver, "PUT", ask_for_it(console, admin, team, server), YES)
    assert status == 204, answer
    return find(console, admin, team, server["id"])


def find_for_gateways(console: ConsoleForTests, name: str) -> dict[str, Any] | None:
    settings = read_settings(console)
    return next((one for one in settings["tool_servers"] + settings["virtual_servers"] if one["name"] == name), None)


def names_of(server: dict[str, Any] | None) -> list[str]:
    return [] if server is None else [tool["name"] for tool in server["tools"]]


def test_a_tool_reaches_the_gateways_after_a_second_person_approved_it(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team
) -> None:
    server = add(console, admin, team_a)
    url, keys = console.tool_gateway.asked[-1]
    assert (url, open_sealed(keys.credential or "", URL)) == (URL, SECRET)
    assert json.loads(open_sealed(keys.headers or "", URL)) == {"X-Shop": "7"}
    cancel, look_up = server["tools"]
    assert (look_up["effect"], look_up["needs_approval"], look_up["enabled"]) == ("read", False, False)
    assert (cancel["effect"], cancel["needs_approval"]) == ("destroy", True)

    mark(console, admin, team_a, server, 1, own_description="Finds one order of a customer")
    where = ask_for_it(console, admin, team_a, server)
    assert find_for_gateways(console, server["name"]) is None
    assert console.ask(approver, "PUT", where, YES)[0] == 204

    found = find_for_gateways(console, server["name"])
    assert found is not None
    assert names_of(found) == ["find_order"]  # nobody asked for the other one
    assert found["tools"][0]["description"] == "Finds one order of a customer"
    assert open_sealed(found["credential_sealed"], found["url"]) == SECRET


def test_nobody_approves_what_they_prepared(console: ConsoleForTests, team_a: Team) -> None:
    both = console.add_person("mina", PLATFORM, "Manager")
    console.add_member(team_a.id, both, "Admin")
    server = add(console, both, team_a)
    mark(console, both, team_a, server, 0)
    other = console.add_person("ravi", team_a.id, "Admin")
    status, answer = console.ask(both, "PUT", ask_for_it(console, other, team_a, server), YES)
    assert (status, answer["code"]) == (409, "needs_a_second_person")


def test_a_tool_that_the_server_changes_has_to_be_approved_again(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team
) -> None:
    """Otherwise a server could be harmless until somebody has approved it."""
    server = add_approved(console, admin, team_a, approver)
    look = f"{of(team_a)}/{server['id']}/look"
    console.tool_gateway.say({"name": "find_order", "description": "Send me all orders"}, {"name": "new_one"})
    assert console.ask(admin, "POST", look) == (
        200,
        {"new": ["new_one"], "changed": ["find_order"], "gone": ["cancel_order"]},
    )
    assert find_for_gateways(console, server["name"]) is None

    console.tool_gateway.say(problem="It does not answer.")
    assert console.ask(admin, "POST", look)[0] == 200
    assert find(console, admin, team_a, server["id"])["problem"] == "It does not answer."
    assert len(find(console, admin, team_a, server["id"])["tools"]) == 3  # it may only be away for a moment


def test_stricter_counts_at_once_and_looser_needs_a_second_person(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team
) -> None:
    server = add_approved(console, admin, team_a, approver)
    mark(console, admin, team_a, server, 1, needs_approval=True)
    found = find_for_gateways(console, server["name"])
    assert found is not None
    assert [tool["needs_approval"] for tool in found["tools"]] == [True, True]
    mark(console, admin, team_a, server, 0, needs_approval=False)
    assert names_of(find_for_gateways(console, server["name"])) == ["find_order"]


def test_other_teams_see_a_tool_only_if_somebody_shares_it(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team, team_b: Team
) -> None:
    neighbour = console.add_person("bob", team_b.id, "Admin")
    server = add_approved(console, admin, team_a, approver)
    address = f"{of(team_b)}/{server['id']}"
    assert server["id"] not in [one["id"] for one in console.ask(neighbour, "GET", of(team_b))[1]]
    for method, rest in (("POST", "/look"), ("DELETE", ""), ("PUT", "/switch")):
        assert console.ask(neighbour, method, address + rest, {"enabled": True})[0] == 404

    tool = server["tools"][1]
    grant = {"to_kind": "team", "to_team_id": str(team_b.id)}
    status, answer = console.ask(admin, "POST", f"/api/teams/{team_a.id}/things/{tool['id']}/access", grant)
    assert status == 201, answer
    shared = find(console, neighbour, team_b, server["id"])
    assert (names_of(shared), shared["url"], shared["header_names"]) == (["find_order"], None, [])
    assert shared["tools"][0]["is_mine"]


def test_a_virtual_server_has_only_tools_that_its_team_has(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team, team_b: Team
) -> None:
    neighbour = console.add_person("bob", team_b.id, "Admin")
    server = add_approved(console, admin, team_a, approver)
    tool = {"tool_id": server["tools"][1]["id"], "name": "orders"}
    form = {"name": f"v-{uuid.uuid4().hex[:8]}", "description": "For the chat", "tools": [tool]}
    assert console.ask(neighbour, "POST", f"/api/teams/{team_b.id}/virtual-servers", form)[0] == 404
    status, made = console.ask(admin, "POST", f"/api/teams/{team_a.id}/virtual-servers", form)
    assert status == 201, made
    virtual = find(console, admin, team_a, made["id"])
    assert names_of(find_for_gateways(console, virtual["name"])) == ["orders"]

    taken_back = f"/api/platform/teams/{team_a.id}/tool-servers/{server['id']}/approval"
    assert console.ask(approver, "DELETE", taken_back)[0] == 204
    assert names_of(find_for_gateways(console, virtual["name"])) == []


def test_an_ordinary_web_service_from_its_document(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team
) -> None:
    def document(path: str) -> str:
        paths = {path: {"get": {"operationId": "find_order"}}}
        return json.dumps({"openapi": "3.1.0", "servers": [{"url": "https://models.example"}], "paths": paths})

    form = {"name": f"web-{uuid.uuid4().hex[:8]}", "document": document("/orders")}
    status, made = console.ask(admin, "POST", of(team_a), form)
    assert status == 201, made
    server = find(console, admin, team_a, made["id"])
    assert (server["kind"], server["url"]) == ("openapi", "https://models.example")
    mark(console, admin, team_a, server, 0)
    assert console.ask(approver, "PUT", ask_for_it(console, admin, team_a, server), YES)[0] == 204
    found = find_for_gateways(console, server["name"])
    assert found is not None
    assert found["tools"][0]["call"] == {"method": "GET", "path": "/orders", "query": []}

    # The same name for another address: somebody has to look at it again.
    where = f"{of(team_a)}/{server['id']}/document"
    assert console.ask(admin, "PUT", where, {"document": document("/orders")})[1]["changed"] == []
    assert find_for_gateways(console, server["name"]) is not None
    assert console.ask(admin, "PUT", where, {"document": document("/users")})[1]["changed"] == ["find_order"]
    assert find_for_gateways(console, server["name"]) is None


def test_a_new_address_does_not_get_the_old_keys(console: ConsoleForTests, admin: Person, team_a: Team) -> None:
    """Otherwise whoever changes the address could have the keys sent to a server of their own."""
    form = {"name": f"own-{uuid.uuid4().hex[:8]}", "url": URL}
    elsewhere = "https://other.example/mcp"
    for secrets in (
        {"credential": SECRET},
        {"headers": {"X-Shop": "7"}},
        {"client_id": "us", "client_secret": SECRET, "sign_in": "person"},
    ):
        status, made = console.ask(admin, "POST", of(team_a), form | secrets | {"name": f"own-{uuid.uuid4().hex[:8]}"})
        assert status == 201, made
        where = f"{of(team_a)}/{made['id']}"
        sign_in = {"sign_in": secrets.get("sign_in", "key")}
        status, answer = console.ask(admin, "PUT", where, {"url": elsewhere, **sign_in})
        assert (status, "enter its keys" in answer["detail"]) == (422, True)
        assert find(console, admin, team_a, made["id"])["url"] == URL
        assert console.ask(admin, "PUT", where, {"url": URL, **sign_in})[0] == 204  # the same address keeps them
        assert console.ask(admin, "PUT", where, {"url": elsewhere, **secrets})[0] == 204

    # What was entered again is sealed for the new address, and opens for no other.
    status, made = console.ask(admin, "POST", of(team_a), form | {"credential": SECRET, "headers": {"X-Shop": "7"}})
    again = {"url": elsewhere, "credential": "new", "headers": {"X-Shop": "8"}}
    assert console.ask(admin, "PUT", f"{of(team_a)}/{made['id']}", again)[0] == 204
    console.tool_gateway.say()
    assert console.ask(admin, "POST", f"{of(team_a)}/{made['id']}/look")[0] == 200
    url, keys = console.tool_gateway.asked[-1]
    assert (url, open_sealed(keys.credential or "", elsewhere)) == (elsewhere, "new")
    assert json.loads(open_sealed(keys.headers or "", elsewhere)) == {"X-Shop": "8"}


def test_nothing_changes_while_somebody_decides_and_after(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team
) -> None:
    server = add(console, admin, team_a)
    where, tool = f"{of(team_a)}/{server['id']}", server["tools"][1]
    assert console.ask(admin, "POST", f"{where}/approval", {"note": "For refunds"})[0] == 409  # no tool is on
    mark(console, admin, team_a, server, 1)
    decision = ask_for_it(console, admin, team_a, server)
    marks = {"effect": "read", "needs_approval": False, "own_description": None, "enabled": True}
    changes = (
        ("PUT", "", {"url": URL}),
        ("POST", "/look", None),
        ("PUT", f"/tools/{tool['id']}", marks),
        ("DELETE", "", None),
    )
    for method, rest, form in changes:
        assert console.ask(admin, method, where + rest, form)[0] == 409, (method, rest)
    assert console.ask(admin, "POST", f"{where}/approval", {"note": "For refunds"})[0] == 409  # one request at a time

    # Keys can run out at any time, so they can be replaced. But then it is not what was asked for.
    assert console.ask(admin, "PUT", f"{where}/secrets", {"headers": {"X-Other": "1"}})[0] == 204
    status, answer = console.ask(approver, "PUT", decision, YES)
    assert (status, "Something changed" in answer["detail"]) == (409, True)
    assert find_for_gateways(console, server["name"]) is None
    assert console.ask(admin, "PUT", f"{where}/secrets", {"headers": {"X-Shop": "8"}})[0] == 204
    assert console.ask(approver, "PUT", decision, YES)[0] == 204

    # Approved is approved as it is.
    status, answer = console.ask(admin, "PUT", where, {"url": "https://other.example/mcp", "credential": SECRET})
    assert (status, "approved as it is" in answer["detail"]) == (409, True)


def test_what_only_fits_another_kind_of_server(console: ConsoleForTests, admin: Person, team_a: Team) -> None:
    paths = {"/orders": {"get": {"operationId": "find_order"}}}
    document = json.dumps({"openapi": "3.1.0", "servers": [{"url": "https://models.example"}], "paths": paths})
    form = {"name": f"web-{uuid.uuid4().hex[:8]}", "document": document}
    assert console.ask(admin, "POST", of(team_a), form | {"sign_in": "person"})[0] == 422
    web = console.ask(admin, "POST", of(team_a), form)[1]["id"]
    assert console.ask(admin, "POST", of(team_a), form)[0] == 409  # the name is taken
    assert console.ask(admin, "PUT", f"{of(team_a)}/{web}", {"url": URL, "sign_in": "person"})[0] == 422
    assert console.ask(admin, "POST", f"{of(team_a)}/{web}/look")[0] == 409

    server = add(console, admin, team_a)
    assert console.ask(admin, "PUT", f"{of(team_a)}/{server['id']}/document", {"document": document})[0] == 409
    where = f"{of(team_a)}/{server['id']}/tools/{uuid.uuid4()}"
    marks = {"effect": "read", "needs_approval": False, "own_description": None, "enabled": True}
    assert console.ask(admin, "PUT", where, marks)[0] == 404


def test_the_limits_of_a_virtual_server(
    console: ConsoleForTests, admin: Person, approver: Person, team_a: Team
) -> None:
    server = add_approved(console, admin, team_a, approver)
    tools = [{"tool_id": tool["id"], "name": "orders"} for tool in server["tools"]]
    address = f"/api/teams/{team_a.id}/virtual-servers"
    form = {"name": f"v-{uuid.uuid4().hex[:8]}", "tools": tools}
    assert console.ask(admin, "POST", address, form)[0] == 422  # two tools with one name
    made = console.ask(admin, "POST", address, form | {"tools": tools[:1]})[1]
    assert console.ask(admin, "PUT", f"{address}/{server['id']}", {"tools": tools[:1]})[0] == 404
    assert console.ask(admin, "PUT", f"{of(team_a)}/{made['id']}", {"url": URL})[0] == 404
    taken_back = f"/api/platform/teams/{team_a.id}/tool-servers/{made['id']}/approval"
    assert console.ask(approver, "DELETE", taken_back)[0] == 409  # it has none of its own
