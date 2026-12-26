"""The Overview page and the list of requests, from the records that a gateway sends to what the console shows."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from control_plane.database.connection import connect
from control_plane.domain.access import Access
from control_plane.domain.people import Session, SignedIn
from control_plane.domain.problems import Unavailable
from control_plane.services import reports
from control_plane.services.visit import Visit
from sqlalchemy import text

from .console import PLATFORM, ConsoleForTests, Person, run_console
from .teams import Team, insert
from .test_traces import add as add_traces
from .test_traces import attempt, trace
from .test_usage_ledger import add as add_usage
from .test_usage_ledger import record
from .throwaway_server import Database, make_settings


@pytest.fixture(scope="module")
def model(database: Database) -> str:
    """The id of a model that is called "groq/small", as in the traces of these tests."""
    with database.transaction("control_platform") as platform:
        provider = insert(
            platform,
            """INSERT INTO control.providers (name, kind, base_url) VALUES ('rp', 'openai_format', 'https://x.example')
               RETURNING id""",
        )
        return str(
            insert(
                platform,
                """INSERT INTO control.models (provider_id, alias, upstream_name, context_window)
                   VALUES (%s, 'groq/small', 'small', 1000) RETURNING id""",
                provider,
            )
        )


@pytest.fixture
def ann(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("ann", team_a.id, "Developer")


@pytest.fixture
def auditor(console: ConsoleForTests) -> Person:
    return console.add_person("vera", PLATFORM, "Viewer")


def ago(**time: float) -> str:
    return (datetime.now(UTC) - timedelta(**time)).isoformat()


def get(console: ConsoleForTests, person: Person, address: str) -> dict[str, Any]:
    status, answer = console.ask(person, "GET", address)
    assert status == 200, answer
    found: dict[str, Any] = answer
    return found


# Overview


def test_the_overview_of_a_team(
    console: ConsoleForTests, database: Database, telemetry: Database, team_a: Team, model: str, ann: Person
) -> None:
    team, now = str(team_a.id), ago()
    add_traces(
        telemetry,
        *[trace(team, started_at=now, total_ms=time) for time in (110, 120, 130)],
        trace(team, started_at=now, total_ms=100_000, fallback_count=1, cache_result="exact_hit"),
        trace(team, started_at=now, served_model=None, status_code=503, error_code="all_providers_failed"),
    )
    unknown = str(uuid.uuid4())
    add_usage(
        database,
        record(team, model_id=model, cost_micro_inr=700, occurred_at=now),
        record(team, model_id=unknown, cost_micro_inr=50, occurred_at=now),
    )

    for span, steps in [("hour", 60), ("day", 24), ("week", 28), ("month", 30)]:
        overview = get(console, ann, f"/api/teams/{team}/overview?span={span}")
        total = overview["total"]
        assert (total["requests"], total["errors"], total["fallbacks"], total["cache_hits"]) == (5, 1, 1, 1), span
        assert (total["tokens"], total["spent_micro_inr"]) == (30, 750), span
        assert 100 <= total["p50_ms"] <= 150
        assert total["p95_ms"] == total["p99_ms"] == 90_000  # the last range has no end: "at least this long"
        assert len(overview["points"]) == steps
        assert overview["points"][-1]["requests"] + overview["points"][-2]["requests"] == 5  # a minute may just end
        assert sum(point["spent_micro_inr"] for point in overview["points"]) == 750
        lines = {line["model"]: (line["requests"], line["spent_micro_inr"]) for line in overview["models"]}
        assert lines == {"groq/small": (4, 700), unknown: (0, 50), None: (1, 0)}
        assert (overview["teams"], overview["has_traces"]) == ([], True)


def test_what_is_older_does_not_count(
    console: ConsoleForTests, database: Database, telemetry: Database, team_a: Team, model: str, ann: Person
) -> None:
    """One request in each: 2 hours, 2 days, 10 days and 40 days ago."""
    team = str(team_a.id)
    moments = [ago(hours=2), ago(days=2), ago(days=10), ago(days=40)]
    add_traces(telemetry, *[trace(team, started_at=moment) for moment in moments])
    add_usage(database, *[record(team, model_id=model, cost_micro_inr=1, occurred_at=moment) for moment in moments])
    for span, expected in [("hour", 0), ("day", 1), ("week", 2), ("month", 3)]:
        total = get(console, ann, f"/api/teams/{team}/overview?span={span}")["total"]
        assert (total["requests"], total["spent_micro_inr"]) == (expected, expected), span
    assert total["p95_ms"] is not None
    assert get(console, ann, f"/api/teams/{team}/overview?span=hour")["total"]["p95_ms"] is None


def test_the_platform_sees_each_team(
    console: ConsoleForTests,
    database: Database,
    telemetry: Database,
    team_a: Team,
    team_b: Team,
    model: str,
    auditor: Person,
) -> None:
    now = ago()
    for team, cost in ((team_a, 10**13), (team_b, 10**12)):  # more than any other test, so these two come first
        add_traces(telemetry, trace(str(team.id), started_at=now))
        add_usage(database, record(str(team.id), model_id=model, cost_micro_inr=cost, occurred_at=now))
    with database.connect("postgres") as administrator:
        administrator.execute("UPDATE control.teams SET is_eval = true WHERE id = %s", [team_b.id])

    def list_teams(address: str) -> list[tuple[str, int]]:
        overview = get(console, auditor, address)
        assert overview["total"]["requests"] == sum(line["requests"] for line in overview["teams"])
        return [(line["team_id"], line["requests"]) for line in overview["teams"][:1]]

    assert list_teams("/api/platform/overview") == [(str(team_a.id), 1)]
    assert list_teams("/api/platform/overview?are_test_teams=true") == [(str(team_b.id), 1)]


def test_who_may_see_usage(console: ConsoleForTests, team_a: Team, team_b: Team, auditor: Person) -> None:
    blind = console.add_person("bo", team_a.id, console.make_role(team_a.id, "tools.use"))
    stranger = console.add_person("ben", team_b.id, "Admin")
    for page in ("overview", "requests", f"requests/{uuid.uuid4()}"):
        assert console.ask(blind, "GET", f"/api/teams/{team_a.id}/{page}")[0] == 403, page
        assert console.ask(stranger, "GET", f"/api/teams/{team_a.id}/{page}")[0] == 404, page
    for page in ("overview", "requests"):
        assert console.ask(auditor, "GET", f"/api/platform/{page}")[0] == 200, page
        assert console.ask(stranger, "GET", f"/api/platform/{page}")[0] == 404, page


# The list


def find(console: ConsoleForTests, person: Person, team: Team, query: str = "") -> list[str]:
    lines = get(console, person, f"/api/teams/{team.id}/requests?{query}")["lines"]
    return [line["request_id"] for line in lines]


def test_each_filter(console: ConsoleForTests, telemetry: Database, team_a: Team, ann: Person) -> None:
    team = str(team_a.id)
    sent = {
        "plain": trace(team, started_at=ago(minutes=9)),
        "error": trace(team, started_at=ago(minutes=8), status_code=503, error_code="x", served_model=None),
        "refused": trace(team, started_at=ago(minutes=7), status_code=429, error_code="budget"),
        "broken": trace(team, started_at=ago(minutes=6), error_code="stream_broken"),
        "fallback": trace(team, started_at=ago(minutes=5), fallback_count=1),
        "hit": trace(team, started_at=ago(minutes=4), cache_result="semantic_hit"),
        "slow": trace(team, started_at=ago(minutes=3), total_ms=9000),
        "other": trace(team, started_at=ago(minutes=2), served_model="big", route="cheap", application="batch"),
        "chat": trace(team, started_at=ago(minutes=1), session_id="chat-7"),
        "old": trace(team, started_at=ago(days=3)),
    }
    add_traces(telemetry, *sent.values())
    names = {one["request_id"]: name for name, one in sent.items()}

    def seen(query: str) -> list[str]:
        return [names[found] for found in find(console, ann, team_a, query)]

    assert seen("") == ["chat", "other", "slow", "hit", "fallback", "broken", "refused", "error", "plain"]
    assert seen("only=errors") == ["broken", "error"]
    assert seen("only=refused") == ["refused"]
    assert seen("only=fallbacks") == ["fallback"]
    assert seen("only=cache_hits") == ["hit"]
    assert seen("slower_than_ms=8999") == ["slow"]
    assert seen("slower_than_ms=9000") == []
    assert seen("model=big") == seen("route=cheap") == seen("application=batch") == ["other"]
    assert seen("application=batch&route=default") == []
    assert seen("conversation=chat-7") == ["chat"]
    assert seen("conversation=chat-8") == []
    strange = console.client.get(f"/api/teams/{team}/requests?model=a%00b", headers=ann.headers)
    assert strange.status_code == 422  # and not "the requests cannot be shown right now", as if we were broken
    assert seen("span=week")[-1] == "old"
    assert seen("route=' OR true --") == []


def test_page_after_page_nothing_is_missing_or_twice(
    console: ConsoleForTests, telemetry: Database, team_a: Team, ann: Person
) -> None:
    """All of them began in the same moment, so only their ids say which comes first."""
    moment = ago(minutes=1)
    sent = [trace(str(team_a.id), started_at=moment) for _ in range(100)]
    add_traces(telemetry, *sent)
    found: list[str] = []
    sizes: list[int] = []
    place: dict[str, str] = {}
    while True:
        answer = console.client.get(f"/api/teams/{team_a.id}/requests", params=place, headers=ann.headers).json()
        found += [line["request_id"] for line in answer["lines"]]
        sizes.append(len(answer["lines"]))
        if answer["next"] is None:
            break
        place = {"older_time": answer["next"]["started_at"], "older_id": answer["next"]["request_id"]}
    assert sizes == [50, 50]  # and the second one, which is just full, promises no third
    assert found == sorted((str(one["request_id"]) for one in sent), reverse=True)
    del place["older_id"]
    assert console.client.get(f"/api/teams/{team_a.id}/requests", params=place, headers=ann.headers).status_code == 422


def test_a_line_names_the_caller_and_the_team(
    console: ConsoleForTests, telemetry: Database, team_a: Team, team_b: Team, ann: Person, auditor: Person
) -> None:
    add_traces(
        telemetry,
        trace(str(team_a.id), started_at=ago(minutes=3), api_key_id=str(team_a.key)),
        trace(str(team_a.id), started_at=ago(minutes=2), api_key_id=None, actor_kind="person", actor_id=str(ann.id)),
        trace(str(team_a.id), started_at=ago(minutes=1)),  # a key that nobody knows
        trace(str(team_b.id), started_at=ago(minutes=1)),
    )
    lines = get(console, ann, f"/api/teams/{team_a.id}/requests")["lines"]
    assert [line["caller"] for line in lines] == [None, "Ann", "chat"]

    everywhere = get(console, auditor, "/api/platform/requests")["lines"]
    with console.database.transaction("control_platform") as platform:
        row = platform.execute("SELECT name FROM control.teams WHERE id = %s", [team_b.id]).fetchone()
    assert row is not None
    assert {line["team_id"]: line["team"] for line in everywhere}[str(team_b.id)] == row[0]
    assert str(team_a.id) in [line["team_id"] for line in everywhere]
    times = [line["started_at"] for line in everywhere]
    assert times == sorted(times, reverse=True)


# One request


def test_one_request_with_every_attempt(
    console: ConsoleForTests, telemetry: Database, team_a: Team, team_b: Team, ann: Person, auditor: Person
) -> None:
    attempts = [attempt(1, provider="gemini", outcome="timeout", status_code=None, is_chaos=True), attempt(2)]
    sent = trace(str(team_a.id), started_at=ago(minutes=1), attempts=attempts, fallback_count=1)
    add_traces(telemetry, sent)
    address = f"requests/{sent['request_id']}"
    seen = get(console, ann, f"/api/teams/{team_a.id}/{address}")
    assert [(one["provider"], one["outcome"], one["is_chaos"]) for one in seen["attempts"]] == [
        ("gemini", "timeout", True),
        ("groq", "success", False),
    ]
    assert (seen["overhead_ms"], seen["strategy"]) == (3.5, "fastest")
    assert seen["guardrail_actions"] == [{"kind": "phone", "count": 1}]
    assert (seen["data_level"], seen["labels"]) == ("confidential", {"region": "south"})
    assert get(console, auditor, f"/api/teams/{team_a.id}/{address}") == seen

    # Under another team it does not exist, although the platform's user could read it.
    assert console.ask(auditor, "GET", f"/api/teams/{team_b.id}/{address}")[0] == 404
    assert console.ask(ann, "GET", f"/api/teams/{team_a.id}/requests/{uuid.uuid4()}")[0] == 404


def test_reading_the_text_stands_in_the_audit_log(
    console: ConsoleForTests, telemetry: Database, team_a: Team, ann: Person, auditor: Person
) -> None:
    sent = trace(str(team_a.id), started_at=ago(minutes=1))
    old = trace(str(team_a.id), started_at=ago(days=20))
    add_traces(telemetry, sent, old)
    address = f"/api/teams/{team_a.id}/requests/{sent['request_id']}/text"

    viewer = console.add_person("vic", team_a.id, "Viewer")
    assert console.ask(viewer, "GET", address)[0] == 403
    assert console.ask(auditor, "GET", address)[0] == 404  # to run the platform is no right to read
    assert console.read_changes(team_a.id, "message") == []

    assert get(console, ann, address) == {"request": sent["request_redacted"], "response": sent["response_redacted"]}
    assert (str(ann.id), "message.read") in console.read_log(team_a.id)
    status, refusal = console.ask(ann, "GET", f"/api/teams/{team_a.id}/requests/{old['request_id']}/text")
    assert (status, "7 days" in refusal["detail"]) == (404, True)
    assert len(console.read_changes(team_a.id, "message")) == 1


# When the other database is away or slow


def test_without_the_traces_only_they_are_missing(
    database: Database, telemetry: Database, team_a: Team, model: str
) -> None:
    add_usage(database, record(str(team_a.id), model_id=model, cost_micro_inr=700, occurred_at=ago()))
    settings = make_settings(database).model_copy(update={"telemetry_database_port": 1})
    with run_console(database, settings) as console:
        ann = console.add_person("ann", team_a.id, "Developer")
        overview = get(console, ann, f"/api/teams/{team_a.id}/overview")
        assert (overview["has_traces"], overview["total"]["spent_micro_inr"]) == (False, 700)
        status, refusal = console.ask(ann, "GET", f"/api/teams/{team_a.id}/requests")
        assert (status, refusal["code"]) == (503, "unavailable")


def test_a_question_that_takes_too_long_is_stopped(
    database: Database, telemetry: Database, team_a: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reports, "PATIENCE_SECONDS", 1)

    async def ask() -> float:
        connections = connect(make_settings(database))
        now = datetime.now(UTC)
        person = SignedIn(team_a.person, "asha@tomato.example", Session(uuid.uuid4(), now, now))
        async with connections.team.begin() as connection:
            visit = Visit(connection, person, Access(team_a.id, frozenset()), None, connections.team_traces)
            started = asyncio.get_running_loop().time()
            with pytest.raises(Unavailable):
                async with reports.open_traces(visit) as traces:
                    await traces.execute(text("SELECT pg_sleep(20)"))
            seconds = asyncio.get_running_loop().time() - started
        await connections.close()
        return seconds

    assert 0.9 < asyncio.run(ask()) < 5
