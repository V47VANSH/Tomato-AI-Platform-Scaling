"""Limits and alerts, through the console's API and from the ingester's side."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team
from .test_usage_ledger import add, record
from .throwaway_server import Database

RUPEE = 1_000_000
ROOM = "https://models.example/services/T1/secret-part?x=1"


@pytest.fixture
def manager(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("mina", team_a.id, "Manager")


@pytest.fixture
def olga(console: ConsoleForTests) -> Person:
    return console.add_person("olga", PLATFORM, "Admin")


def make_limit(console: ConsoleForTests, person: Person, team: uuid.UUID, **changes: object) -> tuple[int, Any]:
    form = {"name": "Each person", "for_each": "person", "period": "day", "limit_micro_inr": 200 * RUPEE, **changes}
    return console.ask(person, "POST", f"/api/teams/{team}/limits", form)


def read_limits(console: ConsoleForTests, person: Person, team: uuid.UUID) -> dict[str, list[dict[str, Any]]]:
    """Without the one that every team of the tests has, and without those of other tests."""
    found = console.ask(person, "GET", f"/api/teams/{team}/limits")[1]
    return {whose: [limit for limit in limits if limit["name"] != "Usual"] for whose, limits in found.items()}


def count(limit: str, subject: str, *, is_over: bool = False) -> dict[str, object]:
    """One limit that a request counts for, as the gateway writes it."""
    ends_at = datetime.now(UTC) + timedelta(hours=-1 if is_over else 1)
    counter = f"{limit}:{subject}:{'old' if is_over else 'now'}"
    return {"limit_id": limit, "subject": subject, "counter": counter, "ends_at": ends_at.isoformat()}


def test_a_team_has_its_own_limits(console: ConsoleForTests, team_a: Team, team_b: Team, manager: Person) -> None:
    status, made = make_limit(console, manager, team_a.id)
    assert status == 201
    assert make_limit(console, manager, team_a.id)[0] == 409  # the same name again
    assert make_limit(console, manager, team_a.id, name="Nothing", limit_micro_inr=None)[0] == 422
    assert make_limit(console, manager, team_a.id, name="All", covers="all")[0] == 403

    stranger = console.add_person("ravi", team_b.id, "Admin")
    address = f"/api/teams/{team_b.id}/limits/{made['id']}"
    form = {"name": "Mine", "for_each": "person", "period": "day", "limit_requests": 1}
    assert console.ask(stranger, "PUT", address, form)[0] == 404
    assert console.ask(stranger, "DELETE", address)[0] == 404
    assert read_limits(console, stranger, team_b.id)["own"] == []
    assert [limit["name"] for limit in read_limits(console, manager, team_a.id)["own"]] == ["Each person"]


def test_what_was_used_of_a_limit(database: Database, console: ConsoleForTests, team_a: Team, manager: Person) -> None:
    limit = make_limit(console, manager, team_a.id)[1]["id"]
    mina = count(limit, f"person:{manager.id}")
    first = record(str(team_a.id), counted_in=[mina, count(limit, f"person:{uuid.uuid4()}", is_over=True)])
    check = record(str(team_a.id), counted_in=[mina], is_check=True)
    add(database, first, check)
    add(database, first)  # once more, after a broken connection

    used = {"micro_inr": 1400, "tokens": 30, "requests": 1}
    [found] = read_limits(console, manager, team_a.id)["own"]
    assert found["used_by"] == [{"subject": "Mina", **used}]
    [mine] = console.ask(manager, "GET", f"/api/teams/{team_a.id}/my-limits")[1]
    assert {name: mine[name] for name in used} == used
    with database.transaction("ingester") as ingester:
        rows = ingester.execute("SELECT counter FROM billing.limits_in_use()").fetchall()
        assert (mina["counter"],) in rows
        assert all("old" not in str(row[0]) for row in rows)

    # Without the right to see usage, a member knows the limit and not who has used it.
    role = console.make_role(team_a.id, "models.call")
    newcomer = console.add_person("noor", team_a.id, role)
    assert read_limits(console, newcomer, team_a.id)["own"][0]["used_by"] == []

    console.ask(manager, "DELETE", f"/api/teams/{team_a.id}/limits/{limit}")
    with database.transaction("ingester") as ingester:
        ingester.execute("SELECT billing.forget_limit_use()")
        assert (mina["counter"],) not in ingester.execute("SELECT counter FROM billing.limits_in_use()").fetchall()


def test_a_limit_for_a_provider_account(
    database: Database, console: ConsoleForTests, team_a: Team, olga: Person
) -> None:
    def only(name: str) -> list[dict[str, object]]:
        return [{"about": "provider", "values": [name]}]

    name = f"account-{uuid.uuid4().hex[:8]}"
    with database.transaction("control_platform") as admin:
        admin.execute(
            """INSERT INTO control.providers (name, kind, base_url) VALUES (%s, 'openai_format', 'https://x.example')""",
            [name],
        )
    wish: dict[str, Any] = {"name": f"Account {uuid.uuid4()}", "for_each": "provider", "covers": "chosen"}
    wish |= {"chosen_teams": [str(team_a.id)]}
    status, problem = make_limit(console, olga, PLATFORM, **wish, only_for=only("no-such-account"))
    assert (status, "no-such-account" in json.dumps(problem)) == (422, True)
    assert make_limit(console, olga, PLATFORM, **wish, exceptions=only("no-such-account"))[0] == 422

    status, made = make_limit(console, olga, PLATFORM, **wish, only_for=only(name))
    assert status == 201
    add(database, record(str(team_a.id), counted_in=[count(made["id"], f"provider:{name}")]))
    [found] = [one for one in read_limits(console, olga, PLATFORM)["own"] if one["id"] == made["id"]]
    assert [(used["subject"], used["requests"]) for used in found["used_by"]] == [(name, 1)]
    assert found["only_for"] == [{"about": "provider", "label": "", "values": [name]}]
    console.ask(olga, "DELETE", f"/api/teams/{PLATFORM}/limits/{made['id']}")


def test_no_policy_asks_for_the_provider_account(console: ConsoleForTests, team_a: Team, manager: Person) -> None:
    """A policy looks at the question before anybody knows who will answer it."""
    group = console.ask(
        manager, "POST", f"/api/teams/{team_a.id}/guardrail-groups", {"name": "g", "checks": [{"kind": "sql"}]}
    )[1]
    form = {"name": "P", "group_id": group["id"], "places": ["question"]}
    form |= {"only_for": [{"about": "provider", "values": ["groq"]}]}
    assert console.ask(manager, "POST", f"/api/teams/{team_a.id}/policies", form)[0] == 422


def test_no_team_can_change_a_limit_of_the_company(
    database: Database, console: ConsoleForTests, team_a: Team, team_b: Team, manager: Person, olga: Person
) -> None:
    wish: dict[str, Any] = {"name": f"Teams {uuid.uuid4()}", "for_each": "team", "covers": "chosen"}
    limit = make_limit(console, olga, PLATFORM, **wish, chosen_teams=[str(team_a.id)])[1]["id"]
    add(database, record(str(team_a.id), counted_in=[count(limit, f"team:{team_a.id}")]))
    [seen] = [one for one in read_limits(console, manager, team_a.id)["companys"] if one["id"] == limit]
    assert (seen["micro_inr"], seen["requests"]) == (700, 1)
    address = f"/api/teams/{team_a.id}/limits/{limit}"
    assert console.ask(manager, "DELETE", address)[0] == 404

    stranger = console.add_person("ravi", team_b.id, "Admin")
    assert limit not in [one["id"] for one in read_limits(console, stranger, team_b.id)["companys"]]
    with database.transaction("control_app", team_b.id) as app:  # also not with a question that no page asks
        assert app.execute("SELECT * FROM control.company_limits(%s)", [team_a.id]).fetchall() == []
        assert app.execute("SELECT * FROM billing.limit_use").fetchall() == []


def alert(about: dict[str, object], **changes: object) -> dict[str, object]:
    counter = f"tomato:{uuid.uuid4()}"
    return {
        "about": {"counter": counter, "period": "month", **about},
        **{"what": "money", "percent": "75", "used": str(7500 * RUPEE), "limit": str(10_000 * RUPEE)},
        **changes,
    }


def add_room(console: ConsoleForTests, person: Person, team: uuid.UUID, **changes: str) -> tuple[int, Any]:
    form = {"name": "On call", "kind": "slack", "address": ROOM, **changes}
    return console.ask(person, "POST", f"/api/teams/{team}/alert-channels", form)


def words_of(request: httpx2.Request) -> str:
    return str(json.loads(request.content)["text"])


def test_an_alert_reaches_the_chat_room_once(console: ConsoleForTests, team_a: Team, manager: Person) -> None:
    status, made = add_room(console, manager, team_a.id)
    assert status == 201
    budget = alert({"team_id": str(team_a.id)})
    sent = len(console.chat_rooms)
    console.handle_alerts(budget, {"about": "nonsense"}, budget)
    console.handle_alerts(budget)
    [request] = console.chat_rooms[sent:]
    assert words_of(request).endswith("has used 75% of its budget this month: ₹7,500 of ₹10,000.")
    assert json.loads(request.content).keys() == {"text"}
    # To the place that was checked, under the name that it was asked for.
    assert request.url.host == "2606:4700::6812:7c0"
    assert (request.headers["Host"], request.extensions["sni_hostname"]) == ("models.example", "models.example")
    assert request.url.raw_path == b"/services/T1/secret-part?x=1"

    found = console.ask(manager, "GET", f"/api/teams/{team_a.id}/alerts")[1]
    assert [(one["percent"], one["name"], one["subject"]) for one in found if one["used"] > 75] == [(75, "", "")]
    channels = console.ask(manager, "GET", f"/api/teams/{team_a.id}/alert-channels")[1]
    [room] = [one for one in channels if one["id"] == made["id"]]
    assert (room["host"], room["last_problem"], room["last_sent_at"] is not None) == ("models.example", "", True)
    assert "secret-part" not in json.dumps([channels, console.read_changes(team_a.id, "budget")])


def test_an_alert_about_a_limit_of_the_company_reaches_both(
    console: ConsoleForTests, team_a: Team, team_b: Team, olga: Person
) -> None:
    wish: dict[str, Any] = {"name": f"Teams {uuid.uuid4()}", "for_each": "team", "covers": "all"}
    limit = make_limit(console, olga, PLATFORM, **wish)[1]["id"]
    console.handle_alerts(alert({"limit_id": limit, "subject": f"team:{team_a.id}"}, percent="100"))
    for team, sees_it in ((team_a.id, True), (PLATFORM, True), (team_b.id, False)):
        person = console.add_person("dev", team, "Viewer")
        names = [one["name"] for one in console.ask(person, "GET", f"/api/teams/{team}/alerts")[1]]
        assert (wish["name"] in names) == sees_it
    console.ask(olga, "DELETE", f"/api/teams/{PLATFORM}/limits/{limit}")


def test_a_channel_that_does_not_answer_is_tried_again(
    database: Database, console: ConsoleForTests, team_a: Team, manager: Person
) -> None:
    broken = "https://models.example/broken"
    channel = add_room(console, manager, team_a.id, kind="webhook", address=broken)[1]["id"]
    address = f"/api/teams/{team_a.id}/alert-channels"
    status, answer = console.ask(manager, "POST", f"{address}/{channel}/test")
    assert (status, "status 500" in json.dumps(answer)) == (422, True)

    console.handle_alerts(alert({"team_id": str(team_a.id)}))
    assert json.loads(console.chat_rooms[-1].content)["alert"]["percent"] == 75  # a program gets the numbers too
    sent = len(console.chat_rooms)
    console.handle_alerts()
    assert len(console.chat_rooms) == sent  # not at once
    for _ in range(8):
        with database.transaction("control_platform") as platform:
            platform.execute("UPDATE control.alert_deliveries SET next_try_at = now()")
        console.handle_alerts()
    assert len(console.chat_rooms) == sent + 5  # and not for ever
    [room] = [one for one in console.ask(manager, "GET", address)[1] if one["id"] == channel]
    assert room["last_problem"] == "It answered with the status 500."


@pytest.mark.parametrize(
    "address", ["https://inside.example/hook", "http://models.example/hook", "https://nobody.example/", "room"]
)
def test_a_channel_leads_to_the_public_internet(
    console: ConsoleForTests, team_a: Team, manager: Person, address: str
) -> None:
    assert add_room(console, manager, team_a.id, address=address)[0] == 422


def test_another_team_reaches_no_channel(console: ConsoleForTests, team_a: Team, team_b: Team, manager: Person) -> None:
    channel = add_room(console, manager, team_a.id)[1]["id"]
    sent = len(console.chat_rooms)
    stranger = console.add_person("ravi", team_b.id, "Admin")
    address = f"/api/teams/{team_b.id}/alert-channels/{channel}"
    assert console.ask(stranger, "POST", f"{address}/test")[0] == 404
    assert console.ask(stranger, "DELETE", address)[0] == 404
    assert len(console.chat_rooms) == sent
