"""What the guardrails found, the marks for false alarms, past texts, and who a check may ask."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team, insert
from .test_traces import add as add_traces
from .test_traces import trace
from .throwaway_server import Database

POLICY = str(uuid.uuid4())


def found(kind: str = "secrets", action: str = "refused", count: int = 1) -> dict[str, Any]:
    return {
        "kind": kind,
        "count": count,
        "policy_id": POLICY,
        "policy": "No secrets",
        "place": "question",
        "action": action,
    }


@pytest.fixture
def dev(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("dev", team_a.id, "Developer")


def now() -> str:
    return datetime.now(UTC).isoformat()


def test_findings_are_counted_once_for_each_request(
    console: ConsoleForTests, telemetry: Database, team_a: Team, team_b: Team, dev: Person
) -> None:
    team = str(team_a.id)
    twice = trace(team, started_at=now(), guardrail_actions=[found(count=3), found("words", "noted"), found(count=2)])
    add_traces(
        telemetry, twice, trace(team, started_at=now(), guardrail_actions=[found(), {"kind": "pan", "count": 1}])
    )
    add_traces(telemetry, twice)  # it arrives again, and nothing changes
    add_traces(telemetry, trace(str(team_b.id), started_at=now(), guardrail_actions=[found()]))

    status, answer = console.ask(dev, "GET", f"/api/teams/{team}/guardrail-findings")
    lines = {(line["policy_id"], line["kind"], line["action"]): line["requests"] for line in answer["found"]}
    assert (status, lines) == (
        200,
        {(POLICY, "secrets", "refused"): 2, (POLICY, "words", "noted"): 1, (None, "pan", ""): 1},
    )
    auditor = console.add_person("vera", PLATFORM, "Viewer")
    of_all = console.ask(auditor, "GET", "/api/platform/guardrail-findings")[1]["found"]
    mine = {line["team_id"] for line in of_all if line["policy_id"] == POLICY}
    assert mine == {team, str(team_b.id)}


def test_a_false_alarm(console: ConsoleForTests, telemetry: Database, team_a: Team, team_b: Team, dev: Person) -> None:
    sent = trace(str(team_a.id), started_at=now(), guardrail_actions=[found()])
    add_traces(telemetry, sent)
    request = f"/api/teams/{team_a.id}/requests/{sent['request_id']}"
    address = f"{request}/false-alarms/{POLICY}"
    assert console.ask(dev, "PUT", address)[0] == 204
    assert console.ask(dev, "PUT", address)[0] == 204  # a second click
    assert console.ask(dev, "GET", request)[1]["false_alarms"] == [POLICY]
    marks = console.ask(dev, "GET", f"/api/teams/{team_a.id}/guardrail-findings")[1]["false_alarms"]
    assert [mark["marked"] for mark in marks if mark["policy_id"] == POLICY] == [1]
    assert len(console.read_changes(team_a.id, "guardrail")) == 1

    assert console.ask(dev, "PUT", f"{request}/false-alarms/{uuid.uuid4()}")[0] == 404  # it found nothing here
    stranger = console.add_person("ravi", team_b.id, "Admin")
    elsewhere = f"/api/teams/{team_b.id}/requests/{sent['request_id']}/false-alarms/{POLICY}"
    assert console.ask(stranger, "PUT", elsewhere)[0] == 404
    assert console.ask(stranger, "DELETE", elsewhere)[0] == 204  # there was nothing to take away
    assert console.ask(dev, "GET", request)[1]["false_alarms"] == [POLICY]
    assert console.ask(dev, "DELETE", address)[0] == 204
    assert console.ask(dev, "GET", request)[1]["false_alarms"] == []


def test_past_requests_to_try_checks_on(
    console: ConsoleForTests, telemetry: Database, team_a: Team, team_b: Team, dev: Person
) -> None:
    parts = [{"type": "text", "text": "Look"}, {"type": "image_url", "image_url": {"url": "x"}}]
    question = {"messages": [{"role": "user", "content": parts}, {"role": "tool", "content": "7"}, "nonsense"]}
    answer = {"content": "Fine", "tool_calls": "find {}"}
    sent = trace(str(team_a.id), started_at=now(), request_redacted=question, response_redacted=answer)
    add_traces(telemetry, sent, trace(str(team_b.id), started_at=now()))
    status, past = console.ask(dev, "GET", f"/api/teams/{team_a.id}/past-requests")
    texts = [("user", "Look"), ("tool", "7"), ("answer", "Fine"), ("call", "find {}")]
    expected = {"request_id": sent["request_id"], "texts": [{"role": role, "text": text} for role, text in texts]}
    assert (status, past) == (200, [expected])
    assert console.read_changes(team_a.id, "message")[0][2] == {"requests": 1}


def add_outsider(database: Database, kind: str, call: str, waits_for: uuid.UUID | None = None) -> str:
    """A model or web service that every team may use. waits_for: who prepared it, and it is not approved yet."""
    unique = f"outside-{uuid.uuid4().hex[:8]}"
    with database.connect("postgres") as administrator:
        provider = insert(
            administrator,
            """INSERT INTO control.providers (name, kind, base_url) VALUES (%s, 'openai_format', 'https://x.example')
               RETURNING id""",
            unique,
        )
        return str(
            insert(
                administrator,
                """INSERT INTO control.models (provider_id, alias, upstream_name, context_window, kind, prepared_by)
                   VALUES (%s, %s, %s, 1000, %s, %s) RETURNING id""",
                *(provider, unique, call, kind, waits_for),
            )
        )


def test_who_a_check_may_ask(console: ConsoleForTests, database: Database, team_a: Team) -> None:
    """The texts go there, so it is always something that a second person has approved."""
    manager = console.add_person("mina", team_a.id, "Manager")

    def save(kind: str, model: object) -> int:
        form = {"name": f"g-{uuid.uuid4().hex[:8]}", "checks": [{"kind": kind, "model_id": model}]}
        return console.ask(manager, "POST", f"/api/teams/{team_a.id}/guardrail-groups", form)[0]

    moderator = add_outsider(database, "moderation", "omni")
    assert save("harmful", moderator) == 201
    assert save("web", moderator) == 422
    assert save("harmful", add_outsider(database, "chat", "gpt")) == 422
    assert save("harmful", add_outsider(database, "moderation", "omni", team_a.person)) == 422
    assert save("harmful", str(uuid.uuid4())) == 422
    assert save("harmful", None) == 422
    assert save("secrets", moderator) == 422
