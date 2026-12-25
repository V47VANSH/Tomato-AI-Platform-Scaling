"""Numbers by model, tool, application, agent and person, tables to download, and access that nobody uses."""

import csv
import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team
from .test_traces import add, trace
from .throwaway_server import Database


@pytest.fixture
def dev(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("dev", team_a.id, "Developer")


def read(console: ConsoleForTests, person: Person, team: Team, by: str) -> list[dict[str, Any]]:
    status, page = console.ask(person, "GET", f"/api/teams/{team.id}/numbers?by={by}&span=day")
    assert status == 200, page
    lines: list[dict[str, Any]] = page["lines"]
    return lines


def test_the_same_requests_in_every_order(
    console: ConsoleForTests, telemetry: Database, team_a: Team, dev: Person
) -> None:
    team = str(team_a.id)
    one = trace(team)
    agent = {"actor_kind": "agent", "agent_id": str(uuid.uuid4()), "application": "news", "on_behalf_of": str(dev.id)}
    tool = {
        "kind": "tool",
        "route": "shop",
        "requested_model": "shop/refund",
        "served_model": None,
        "cost_micro_inr": 0,
    }
    add(
        telemetry,
        one,
        one,  # twice, and it counts once
        trace(team, status_code=429, error_code="rate_limit_exceeded", served_model=None, cost_micro_inr=0),
        trace(team, status_code=502, error_code="no_provider", served_model=None, cost_micro_inr=0, route="slow"),
        trace(team, **agent, cost_micro_inr=900),
        trace(team, **agent, **tool),
    )
    add(telemetry, one)

    first, second = read(console, dev, team_a, "model")
    assert (first["name"], first["requests"], first["cost_micro_inr"], first["input_tokens"]) == (
        "groq/small",
        2,
        1600,
        20,
    )
    assert (second["name"], second["requests"], second["refused"], second["failed"]) == (None, 2, 1, 1)
    assert {line["name"]: line["requests"] for line in read(console, dev, team_a, "route")} == {"default": 3, "slow": 1}
    [refund] = read(console, dev, team_a, "tool")
    assert (refund["name"], refund["requests"], refund["average_ms"]) == ("shop/refund", 1, 42)
    news, chat = read(console, dev, team_a, "application")
    assert (news["name"], news["requests"], news["tool_calls"], chat["name"]) == ("news", 1, 1, "support-chat")
    assert [line["name"] for line in read(console, dev, team_a, "agent")] == ["news"]
    [person] = read(console, dev, team_a, "person")
    assert (person["name"], person["cost_micro_inr"]) == ("Dev", 900)


def test_only_the_platform_sees_all_teams(
    console: ConsoleForTests, telemetry: Database, team_a: Team, team_b: Team
) -> None:
    """An auditor: a role of the Platform team that may see numbers, and nothing else."""
    add(telemetry, trace(str(team_a.id)), trace(str(team_b.id)))
    stranger = console.add_person("stranger", team_b.id, "Admin")
    assert console.ask(stranger, "GET", f"/api/teams/{team_a.id}/numbers?by=model")[0] == 404
    assert console.ask(stranger, "GET", "/api/platform/numbers?by=team")[0] == 404
    assert console.ask(stranger, "GET", f"/api/teams/{team_b.id}/numbers?by=team")[0] == 422

    boss = console.add_person("boss", PLATFORM, "Admin")
    role = {"name": f"Auditor {uuid.uuid4().hex[:6]}", "permissions": ["platform.usage.read"]}
    status, made = console.ask(boss, "POST", f"/api/teams/{PLATFORM}/roles", role)
    assert status == 201, made
    auditor = console.add_person("auditor", PLATFORM, uuid.UUID(made["id"]))
    status, page = console.ask(auditor, "GET", "/api/platform/numbers?by=team&span=day")
    assert status == 200
    assert len([line for line in page["lines"] if line["requests"] >= 1]) >= 2
    text = f"/api/teams/{team_a.id}/requests/{uuid.uuid4()}/text"
    assert console.ask(auditor, "GET", text)[0] in (403, 404)


def test_a_table_to_download_has_no_formulas(
    console: ConsoleForTests, telemetry: Database, team_a: Team, dev: Person
) -> None:
    add(telemetry, trace(str(team_a.id), application="=1+1", error_code=None))

    def download(what: str) -> list[dict[str, str]]:
        answer = console.client.get(f"/api/teams/{team_a.id}/downloads/{what}", headers=dev.headers)
        assert answer.status_code == 200
        assert answer.headers["Content-Disposition"].startswith("attachment; filename=")
        return list(csv.DictReader(io.StringIO(answer.text)))

    [line] = download("requests")
    assert (line["application"], line["served_model"], line["error_code"]) == ("'=1+1", "groq/small", "")
    assert "[PHONE_1]" not in str(line)
    assert download("numbers?by=application")[0]["name"] == "'=1+1"
    entries = download("audit-log")
    assert entries[0]["action"] == "team.requests_downloaded"  # that somebody took them away can be seen


def test_access_that_nobody_uses(
    console: ConsoleForTests, database: Database, telemetry: Database, team_a: Team, dev: Person
) -> None:
    mina = console.add_person("mina", team_a.id, "Admin")
    asha = console.add_person("asha", team_a.id, "Viewer")
    route = f"/api/teams/{team_a.id}/things/{team_a.route}/access"
    for person in (dev, asha):
        form = {"to_kind": "person", "to_id": str(person.id), "to_team_id": str(team_a.id)}
        status, answer = console.ask(mina, "POST", route, form)
        assert status in (200, 201, 204), answer
    unused = f"/api/teams/{team_a.id}/unused-access"
    assert console.ask(mina, "GET", unused) == (200, [])  # too new to judge
    with database.transaction("postgres") as owner:
        owner.execute(
            "UPDATE control.grants SET created_at = now() - interval '40 days' WHERE thing_id = %s", [team_a.route]
        )

    a_week_ago = datetime.now(UTC) - timedelta(days=7)
    add(
        telemetry,
        trace(
            str(team_a.id), actor_kind="person", actor_id=str(dev.id), route="chat", started_at=a_week_ago.isoformat()
        ),
    )
    [found] = console.ask(mina, "GET", unused)[1]
    assert (found["to_name"], found["kind"], found["last_used_at"]) == ("Asha", "route", None)


def test_nobody_else_sees_unused_access(console: ConsoleForTests, team_a: Team, dev: Person) -> None:
    assert console.ask(dev, "GET", f"/api/teams/{team_a.id}/unused-access")[0] == 403
