"""The report of a route: which of its models does best, and how its shadow compares."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team
from .test_traces import add, attempt, read, trace
from .throwaway_server import Database


@pytest.fixture
def dev(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("dev", team_a.id, "Developer")


def ask(
    console: ConsoleForTests, person: Person, team: Team, route: object = None, span: str = "day"
) -> dict[str, Any]:
    address = f"/api/teams/{team.id}/routes/{team.route}/report?span={span}"
    status, report = console.ask(person, "GET", address)
    assert status == 200, report
    return dict(report)


def by_route(team: Team, model: str, **changes: object) -> dict[str, object]:
    """A request that went by the team's route "chat"."""
    more: dict[str, object] = {"served_model": model, "attempts": [attempt(1, model=model)], **changes}
    return trace(str(team.id), route="chat", strategy="weighted", **more)


def copy_of(original: dict[str, object], **changes: object) -> dict[str, object]:
    more = {"kind": "shadow", "parent_request_id": original["request_id"], "strategy": "direct", **changes}
    return original | {"request_id": str(uuid.uuid4()), "requested_model": "tried", "served_model": "tried"} | more


def test_each_model_has_the_requests_that_went_to_it_first(
    console: ConsoleForTests, telemetry: Database, team_a: Team, dev: Person
) -> None:
    helped = by_route(team_a, "b", attempts=[attempt(1, model="a", outcome="timeout"), attempt(2, model="b")])
    good = by_route(team_a, "a", total_ms=100, cost_micro_inr=500)
    add(
        telemetry,
        good,
        by_route(team_a, "a", total_ms=300, cost_micro_inr=700),
        helped,
        by_route(team_a, "b", total_ms=50, cost_micro_inr=100),
        by_route(team_a, "a", attempts=[attempt(1, model="a", outcome="caller_left")]),
        # None of these went by the route.
        by_route(team_a, "a", cache_result="exact", attempts=[]),
        by_route(team_a, "a") | {"strategy": "direct"},
        by_route(team_a, "a") | {"kind": "eval"},
        by_route(team_a, "a") | {"route": "other"},
        by_route(team_a, "a", started_at=(datetime.now(UTC) - timedelta(days=3)).isoformat()),
    )
    opinion = f"/api/teams/{team_a.id}/requests/{good['request_id']}/opinion"
    assert console.ask(dev, "PUT", opinion, {"is_good": True, "reason": None})[0] == 204

    report = ask(console, dev, team_a)
    first, second = report["shares"]
    assert (first["model"], first["requests"], first["failed"]) == ("a", 3, 1)
    assert (first["p50_ms"], first["micro_inr_each"]) == (200, 600)  # only what it answered itself
    assert (second["model"], second["requests"], second["failed"], second["p50_ms"]) == ("b", 1, 0, 50)
    assert report["opinions"] == [{"model": "a", "good": 1, "bad": 0}]
    assert (report["route"]["name"], report["comparisons"], report["pairs"]) == ("chat", [], [])
    assert sum(share["requests"] for share in ask(console, dev, team_a, span="week")["shares"]) == 5


def test_a_copy_is_beside_its_original_and_counts_nowhere_else(
    console: ConsoleForTests, telemetry: Database, team_a: Team, dev: Person
) -> None:
    originals = [by_route(team_a, "a", total_ms=time, cost_micro_inr=400) for time in (100, 200, 300)]
    copies = [copy_of(one, total_ms=80, cost_micro_inr=100) for one in originals[:2]]
    broken = copy_of(originals[2], error_code="provider_error", status_code=502, total_ms=9000, cost_micro_inr=0)
    add(telemetry, *originals, *copies, broken)

    report = ask(console, dev, team_a)
    assert [(share["model"], share["requests"]) for share in report["shares"]] == [("a", 3)]
    [comparison] = report["comparisons"]
    assert (comparison["model"], comparison["shadow"]) == ("a", "tried")
    live, copied = comparison["live"], comparison["copied"]
    assert (live["requests"], live["failed"], live["p50_ms"], live["micro_inr_each"]) == (3, 0, 200, 400)
    assert (copied["requests"], copied["failed"], copied["p50_ms"], copied["micro_inr_each"]) == (3, 1, 80, 100)
    assert {pair["copy_error"] for pair in report["pairs"]} == {None, "provider_error"}
    assert {pair["request_id"] for pair in report["pairs"]} == {one["request_id"] for one in originals}

    team = str(team_a.id)
    for table in ("traffic_minute", "traffic_hour", "use_hour"):
        assert read(telemetry, team, f"SELECT sum(requests) FROM telemetry.{table}") == [(3,)], table  # noqa: S608
    found = "SELECT sum(requests) FROM telemetry.findings_hour"
    assert read(telemetry, team, found) == [(3,)]
    listed = console.ask(dev, "GET", f"/api/teams/{team}/requests?span=day")[1]["lines"]
    assert {one["request_id"] for one in listed} == {one["request_id"] for one in originals}
    assert console.ask(dev, "GET", f"/api/teams/{team}/requests/{copies[0]['request_id']}")[0] == 200


def test_nobody_sees_the_route_or_the_requests_of_others(
    console: ConsoleForTests, telemetry: Database, team_a: Team, team_b: Team, dev: Person
) -> None:
    of_b = by_route(team_b, "a")
    add(telemetry, of_b, copy_of(of_b))
    auditor = console.add_person("vera", PLATFORM, "Viewer")  # may see every team, but this report is about one
    for person in (dev, auditor):
        report = ask(console, person, team_a)  # both teams have a route "chat"
        assert (report["shares"], report["comparisons"], report["pairs"]) == ([], [], [])
    assert len(ask(console, auditor, team_b)["pairs"]) == 1
    assert console.ask(dev, "GET", f"/api/teams/{team_a.id}/routes/{team_b.route}/report")[0] == 404
