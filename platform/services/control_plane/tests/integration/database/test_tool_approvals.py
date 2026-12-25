"""Calls of tools that wait for a person (docs/decisions/0056-approval-of-calls-v1.md)."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
import pytest

from .calls import ask_gateway
from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team
from .throwaway_server import Database


@pytest.fixture
def mina(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("mina", team_a.id, "Manager")


def list_calls(console: ConsoleForTests, person: Person, team: Team) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = console.ask(person, "GET", f"/api/teams/{team.id}/tool-calls")[1]
    return calls


def decide(console: ConsoleForTests, person: Person, team: Team, call: str, reason: str = "") -> int:
    form = {"is_approved": not reason, "reason": reason}
    return console.ask(person, "PUT", f"/api/teams/{team.id}/tool-calls/{call}", form)[0]


def test_an_approval_counts_once_and_for_exactly_this_call(
    console: ConsoleForTests, team_a: Team, mina: Person
) -> None:
    first = ask_gateway(console, team_a.id)
    assert first["status"] == "waiting"
    assert ask_gateway(console, team_a.id)["id"] == first["id"]  # asking again does not make two of it
    assert decide(console, mina, team_a, first["id"]) == 204
    assert decide(console, mina, team_a, first["id"]) == 409  # only once

    assert ask_gateway(console, team_a.id, number=2)["status"] == "waiting"  # other values
    assert ask_gateway(console, team_a.id) == {"id": first["id"], "status": "approved", "reason": ""}
    again = ask_gateway(console, team_a.id)
    assert (again["status"], again["id"] == first["id"]) == ("waiting", False)
    assert decide(console, mina, team_a, again["id"], "Not twice") == 204
    assert ask_gateway(console, team_a.id) == {"id": again["id"], "status": "refused", "reason": "Not twice"}


def test_two_gateways_cannot_use_the_same_approval(console: ConsoleForTests, team_a: Team, mina: Person) -> None:
    call = ask_gateway(console, team_a.id)["id"]
    assert decide(console, mina, team_a, call) == 204
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda _: ask_gateway(console, team_a.id)["status"], range(8)))
    assert sorted(answers) == ["approved", *["waiting"] * 7]


def test_nobody_decides_about_their_own_call(
    console: ConsoleForTests, database: Database, team_a: Team, mina: Person
) -> None:
    call = ask_gateway(console, team_a.id, person=mina)["id"]
    assert decide(console, mina, team_a, call) == 409
    [seen] = list_calls(console, mina, team_a)
    assert (seen["asked_by"], seen["is_mine"], seen["status"]) == ("Mina", True, "waiting")
    # Not even if our code forgot to look.
    with pytest.raises(psycopg.errors.CheckViolation), database.transaction("postgres") as owner:
        owner.execute("UPDATE control.tool_calls SET decided_by = person_id WHERE id = %s", (call,))
    assert decide(console, console.add_person("omar", team_a.id, "Admin"), team_a, call) == 204


def test_who_sees_and_decides(console: ConsoleForTests, team_a: Team, team_b: Team, mina: Person) -> None:
    dev = console.add_person("dev", team_a.id, "Developer")
    call = ask_gateway(console, team_a.id)["id"]
    ask_gateway(console, team_a.id, number=2, person=dev)
    assert len(list_calls(console, mina, team_a)) == 2
    assert [one["is_mine"] for one in list_calls(console, dev, team_a)] == [True]  # only what they wanted themselves
    assert decide(console, dev, team_a, call) == 403

    stranger = console.add_person("ravi", team_b.id, "Admin")
    assert list_calls(console, stranger, team_b) == []
    assert decide(console, stranger, team_b, call) == 404
    assert ask_gateway(console, team_b.id)["id"] != call  # the same call of another team is another one


def test_a_call_waits_for_a_day(console: ConsoleForTests, database: Database, team_a: Team, mina: Person) -> None:
    call = ask_gateway(console, team_a.id)["id"]
    with database.transaction("postgres") as owner:
        owner.execute("UPDATE control.tool_calls SET ends_at = now() WHERE id = %s", (call,))
    assert decide(console, mina, team_a, call) == 409
    assert ask_gateway(console, team_a.id)["id"] != call


def test_a_team_has_its_own_rules_and_those_of_the_company(
    console: ConsoleForTests, team_a: Team, team_b: Team, mina: Person
) -> None:
    address = f"/api/teams/{team_a.id}/tool-rules"
    over = {"name": "amount", "is": "over", "value": "500"}
    status, own = console.ask(mina, "POST", address, {"name": "Refunds", "tools": ["shop/*"], "arguments": [over]})
    assert status == 201
    for wrong in (
        {"name": "Refunds"},
        {"name": "A", "arguments": [over | {"value": "much"}]},
        {"name": "A", "tools": ["shop"]},
        {"name": "A", "covers": "all"},
    ):
        assert console.ask(mina, "POST", address, wrong)[0] in (403, 409, 422), wrong

    olga = console.add_person("olga", PLATFORM, "Admin")
    for_all = {"name": "No deleting", "covers": "all", "outcome": "refuse", "effects": ["destroy"]}
    status, companys = console.ask(olga, "POST", f"/api/teams/{PLATFORM}/tool-rules", for_all)
    assert status == 201
    told = console.ask(mina, "GET", address)[1]
    assert [(rule["name"], rule["arguments"]) for rule in told["own"]] == [("Refunds", [over])]
    assert "No deleting" in [rule["name"] for rule in told["companys"]]

    assert console.ask(mina, "PUT", f"{address}/{companys['id']}", {"name": "Nothing"})[0] == 404
    assert console.ask(olga, "DELETE", f"/api/teams/{PLATFORM}/tool-rules/{companys['id']}")[0] == 204
    ravi = console.add_person("ravi", team_b.id, "Admin")
    assert console.ask(ravi, "DELETE", f"/api/teams/{team_b.id}/tool-rules/{own['id']}")[0] == 404
