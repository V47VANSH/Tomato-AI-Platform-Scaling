"""What holds for every address of the console, made from the list of addresses. So a new one cannot be forgotten."""

import uuid

import pytest
from control_plane.api.person_access import TeamRule, list_addresses
from fastapi import FastAPI

from .console import PLATFORM, ConsoleForTests
from .teams import Team
from .test_traces import add as add_traces
from .test_traces import trace
from .throwaway_server import Database


@pytest.fixture(scope="module")
def lists_of_a_team(console: ConsoleForTests) -> list[str]:
    """Every address with which the Platform team may look into a team, and which needs nothing but the team."""
    app = console.client.app
    assert isinstance(app, FastAPI)
    found = [
        address.path
        for address in list_addresses(app)
        if address.method == "GET"
        and isinstance(address.rule, TeamRule)
        and address.rule.platform
        and address.path.count("{") == 1
    ]
    assert len(found) >= 12
    return found


def fill(database: Database, telemetry: Database, team: Team) -> None:
    """Something that every list can show, and that must not appear in the list of another team."""
    add_traces(telemetry, trace(str(team.id)))
    with database.connect("postgres") as administrator:
        administrator.execute(
            "INSERT INTO billing.usage_hour VALUES (now(), %s, %s, 1, 10, 1, 5)", [team.id, uuid.uuid4()]
        )


def test_the_platform_sees_of_a_team_what_the_team_sees(
    console: ConsoleForTests,
    database: Database,
    telemetry: Database,
    team_a: Team,
    team_b: Team,
    lists_of_a_team: list[str],
) -> None:
    """A team's database user sees one team, the platform's sees all. There only our own filter keeps them apart."""
    for team in (team_a, team_b):
        fill(database, telemetry, team)
    member = console.add_person("ann", team_a.id, "Admin")
    visitor = console.add_person("olga", PLATFORM, "Viewer")
    for address in lists_of_a_team:
        place = address.replace("{team_id}", str(team_a.id))
        if address.endswith("/numbers"):  # it has to know by what to sort
            place += "?by=model"
        status, seen = console.ask(member, "GET", place)
        assert status == 200, address
        if address == "/api/teams/{team_id}":  # only here it matters who is looking
            seen.update(role=None, permissions=[])
        if address.endswith("/members"):  # who only looks sees no email
            seen = [{**one, "email": None} for one in seen]
        status, seen_too = console.ask(visitor, "GET", place)
        assert status == 200, address
        if address.endswith("/downloads/audit-log"):  # that Ann took it away is an entry too
            assert "team.audit_log_downloaded" in seen_too
        else:
            assert seen_too == seen, address
        assert str(team_b.id) not in str(seen), address
