"""Numbers for assistants: who gets a report key, what it shows, and when it stops (docs/decisions/0068)."""

import json
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any

import pytest
from control_plane.api.service_access import ServiceAccess
from control_plane.apps import create_internal_app
from control_plane.database.connection import connect
from control_plane.domain.passes import PassKeys
from control_plane.domain.usage_report import INDIA
from control_plane.services.gateway_settings import GatewaySettings
from fastapi.testclient import TestClient

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team
from .test_traces import add as add_traces
from .test_traces import trace
from .test_usage_ledger import add as add_usage
from .test_usage_ledger import record
from .throwaway_server import ENCRYPTION_KEY, GATEWAY_TOKEN, Database, make_settings

NOON = datetime.combine(datetime.now(INDIA).date(), time(12), INDIA)
YESTERDAY = NOON - timedelta(days=1)


@dataclass
class Assistant:
    """What the tool gateway sends for one."""

    gateway: TestClient

    def ask(self, key: str, report: str = "spend_and_usage", **arguments: object) -> tuple[bool, Any]:
        """Whether it is a mistake, and the answer."""
        arguments = {name.rstrip("_"): value for name, value in arguments.items()}  # "from" is a word of Python
        answer = self.gateway.post(
            "/internal/reports",
            json={"key": key, "report": report, "arguments": arguments},
            headers={"Authorization": f"Bearer {GATEWAY_TOKEN}"},
        )
        assert answer.status_code == 200, answer.text
        text, is_mistake = answer.json()["text"], answer.json()["is_mistake"]
        return is_mistake, text if is_mistake else json.loads(text)


@pytest.fixture
def assistant(database: Database) -> Iterator[Assistant]:
    connections = connect(make_settings(database))
    pass_keys = PassKeys(ENCRYPTION_KEY)
    settings = GatewaySettings(connections.snapshot, pass_keys.describe())
    access = ServiceAccess({"gateway": GATEWAY_TOKEN, "agent_runtime": "another-token"})
    with TestClient(create_internal_app(connections, access, settings, pass_keys=pass_keys)) as client:
        yield Assistant(client)


@pytest.fixture
def key_of(console: ConsoleForTests) -> Callable[[Person, uuid.UUID], str]:
    def make(person: Person, team: uuid.UUID) -> str:
        status, made = console.ask(person, "POST", f"/api/teams/{team}/report-keys", {"name": "My assistant"})
        assert status == 201, made
        return str(made["secret"])

    return make


@pytest.fixture
def two_teams(database: Database, telemetry: Database, team_a: Team, team_b: Team) -> tuple[str, str]:
    """Yesterday A spent 700 and B 5,000 millionths of a rupee. Today A spent 40 more. Return their names."""
    model = str(uuid.uuid4())
    for team, cost, moment in ((team_a, 700, YESTERDAY), (team_b, 5000, YESTERDAY), (team_a, 40, NOON)):
        at = moment.isoformat()
        add_usage(database, record(str(team.id), model_id=model, cost_micro_inr=cost, occurred_at=at))
        add_traces(telemetry, trace(str(team.id), started_at=at, cost_micro_inr=cost, total_ms=120))
    with database.transaction("control_platform") as platform:
        rows = platform.execute("SELECT id, name FROM control.teams WHERE id = ANY(%s)", [[team_a.id, team_b.id]])
        names = {id: name for id, name in rows.fetchall()}
    return names[team_a.id], names[team_b.id]


Keys = Callable[[Person, uuid.UUID], str]


def test_a_report_key_is_small_and_ends(console: ConsoleForTests, team_a: Team, key_of: Keys) -> None:
    viewer = console.add_person("vera", team_a.id, "Viewer")
    key_of(viewer, team_a.id)
    key = console.ask(viewer, "GET", f"/api/teams/{team_a.id}/keys")[1][0]
    assert (key["owner_kind"], key["owner_id"], key["uses"], key["rpm_limit"]) == (
        *("person", str(viewer.id)),
        ["reports"],
        30,
    )
    assert datetime.fromisoformat(key["expires_at"]) < datetime.now(INDIA) + timedelta(days=30, minutes=1)
    for days in (0, 31):
        form = {"name": "x", "days": days}
        assert console.ask(viewer, "POST", f"/api/teams/{team_a.id}/report-keys", form)[0] == 422


def test_which_team_spent_the_most_yesterday(
    console: ConsoleForTests, assistant: Assistant, team_a: Team, two_teams: tuple[str, str], key_of: Keys
) -> None:
    ours, theirs = two_teams
    boss = key_of(console.add_person("boss", PLATFORM, "Viewer"), PLATFORM)
    is_mistake, answer = assistant.ask(boss, from_="yesterday", by="team")
    assert not is_mistake, answer
    spent = {line["team"]: line["spent_inr"] for line in answer["lines"] if line["team"] in two_teams}
    assert spent == {ours: 0.0007, theirs: 0.005}
    assert [line["team"] for line in answer["lines"] if line["team"] in two_teams] == [theirs, ours]
    assert answer["from"] == answer["to"] == YESTERDAY.date().isoformat()

    _, one = assistant.ask(boss, from_="yesterday", team=theirs.upper(), by="team")
    assert [line["team"] for line in one["lines"]] == [theirs]
    assert one["all_together"]["spent_inr"] == 0.005


def test_a_key_of_a_team_shows_only_that_team(
    console: ConsoleForTests, assistant: Assistant, team_a: Team, two_teams: tuple[str, str], key_of: Keys
) -> None:
    key = key_of(console.add_person("ann", team_a.id, "Developer"), team_a.id)
    for by in ("model", "day"):
        _, answer = assistant.ask(key, from_="yesterday", to="today", by=by)
        assert answer["all_together"]["spent_inr"] == 0.00074, by
    assert [(line["day"], line["requests"]) for line in answer["lines"]] == [
        (YESTERDAY.date().isoformat(), 1),
        (NOON.date().isoformat(), 1),
    ]
    _, by_application = assistant.ask(key, from_="yesterday", by="application")
    assert [(line["application"], line["requests"], line["spent_inr"]) for line in by_application["lines"]] == [
        ("support-chat", 1, 0.0007)
    ]
    is_mistake, words = assistant.ask(key, team=two_teams[1])
    assert is_mistake
    assert "no team" in words


def test_delay_and_errors(
    console: ConsoleForTests, assistant: Assistant, telemetry: Database, team_a: Team, key_of: Keys
) -> None:
    team, at = str(team_a.id), YESTERDAY.isoformat()
    failed = trace(team, started_at=at, served_model=None, status_code=503, error_code="all_providers_failed")
    add_traces(
        telemetry,
        trace(team, started_at=at, total_ms=110),
        trace(team, started_at=at, total_ms=4000, served_model="groq/slow", fallback_count=1),
        failed,
    )
    key = key_of(console.add_person("ann", team_a.id, "Viewer"), team_a.id)
    _, answer = assistant.ask(key, "delay_and_errors", from_="yesterday")  # without "by": models
    total = answer["all_together"]
    assert (total["requests"], total["errors"], total["needed_another_provider"]) == (3, 1, 1)
    assert answer["lines"][0]["model"] == "groq/slow"
    _, by_person = assistant.ask(key, "delay_and_errors", from_="yesterday", by="application")
    assert (by_person["lines"][0]["errors"], by_person["lines"][0]["requests"]) == (1, 3)


@pytest.mark.parametrize(
    ("arguments", "words"),
    [
        ({"from_": "2026-13-01"}, "from"),
        ({"from_": "last week"}, "from"),
        ({"from_": "today", "to": "yesterday"}, "earlier"),
        ({"from_": "2999-01-01", "to": "2999-01-02"}, "still to come"),
        ({"from_": "2025-01-01", "to": "2026-01-01"}, "92 days"),
        ({"by": "message"}, "by"),
        ({"sql": "SELECT 1"}, "sql"),
    ],
)
def test_a_question_that_makes_no_sense(
    console: ConsoleForTests, assistant: Assistant, team_a: Team, key_of: Keys, arguments: dict[str, object], words: str
) -> None:
    key = key_of(console.add_person("ann", team_a.id, "Viewer"), team_a.id)
    is_mistake, answer = assistant.ask(key, "spend_and_usage", **arguments)
    assert is_mistake
    assert words in answer


def test_when_a_report_key_stops(
    console: ConsoleForTests, assistant: Assistant, database: Database, team_a: Team, key_of: Keys
) -> None:
    """Each time for a reason of its own, and the key itself was not touched except in the last two."""
    admin = console.add_person("admin", team_a.id, "Admin")

    def works(key: str) -> bool:
        return not assistant.ask(key)[0]

    def change(statement: str, *values: object) -> None:
        with database.transaction("control_platform") as platform:
            platform.execute(statement, list(values))

    ann = console.add_person("ann", team_a.id, "Viewer")
    key = key_of(ann, team_a.id)
    assert works(key)
    for missing in ("usage.read", "report_keys.create"):
        kept = {"usage.read", "report_keys.create"} - {missing}
        role = console.make_role(team_a.id, *kept)
        change("UPDATE control.team_members SET role_id = %s WHERE user_id = %s", role, ann.id)
        assert not works(key), missing
    change(
        "UPDATE control.team_members SET role_id = %s WHERE user_id = %s",
        console.find_role(team_a.id, "Viewer"),
        ann.id,
    )
    assert works(key)

    change("UPDATE control.users SET disabled_at = now() WHERE id = %s", ann.id)
    assert not works(key)
    change("UPDATE control.users SET disabled_at = NULL WHERE id = %s", ann.id)
    assert works(key)
    assert console.ask(admin, "DELETE", f"/api/teams/{team_a.id}/members/{ann.id}")[0] == 204
    assert not works(key)

    bob = console.add_person("bob", team_a.id, "Viewer")
    ended, revoked = key_of(bob, team_a.id), key_of(bob, team_a.id)
    with database.transaction("control_app", team_a.id) as app:
        app.execute("UPDATE control.api_keys SET expires_at = now() WHERE prefix = %s", [ended[:8]])
    assert not works(ended)
    ids = {one["prefix"]: one["id"] for one in console.ask(bob, "GET", f"/api/teams/{team_a.id}/keys")[1]}
    assert works(revoked)
    assert console.ask(bob, "DELETE", f"/api/teams/{team_a.id}/own-keys/{ids[revoked[:8]]}")[0] == 204
    assert not works(revoked)


def test_no_other_key_and_no_other_service_reads_numbers(
    console: ConsoleForTests, assistant: Assistant, team_a: Team
) -> None:
    dev = console.add_person("dev", team_a.id, "Developer")
    own = console.ask(dev, "POST", f"/api/teams/{team_a.id}/own-keys", {"name": "Laptop"})[1]["secret"]
    for key in (own, "tmt_unknown", ""):
        assert assistant.ask(key)[0], key
    question = {"key": own, "report": "spend_and_usage", "arguments": {}}
    for token in ("another-token", "wrong"):
        answer = assistant.gateway.post(
            "/internal/reports", json=question, headers={"Authorization": f"Bearer {token}"}
        )
        assert answer.status_code in (401, 403)


def test_nobody_else_gets_the_name_of_our_own_server(console: ConsoleForTests) -> None:
    boss = console.add_person("boss", PLATFORM, "Admin")
    form = {"name": "tomato", "description": "", "kind": "mcp", "url": "https://tools.example/mcp"}
    status, answer = console.ask(boss, "POST", f"/api/teams/{PLATFORM}/tool-servers", form)
    assert (status, "is the name of another" in str(answer)) == (409, True), answer
