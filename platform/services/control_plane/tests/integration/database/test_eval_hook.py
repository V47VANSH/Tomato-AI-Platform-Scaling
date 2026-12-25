"""The test hook from its address to the tables. Anybody can call it, so its limits are the only fence."""

import asyncio
import hashlib
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from control_plane.api.service_access import ServiceAccess
from control_plane.apps import create_internal_app
from control_plane.database.connection import connect
from control_plane.database.migrate import migrate_forwards
from control_plane.domain.eval_team import EvalLimits
from control_plane.services.catalog import add_missing, read_test_catalog
from control_plane.services.eval_teams import EvalTeams
from control_plane.services.gateway_settings import GatewaySettings
from control_plane.settings import Settings
from fastapi.testclient import TestClient

from .throwaway_server import GATEWAY_TOKEN, Database, create_database, describe_environment

TOKEN = {"Authorization": f"Bearer {GATEWAY_TOKEN}"}
LIMITS = EvalLimits(per_minute=3, per_day=5, per_day_in_total=7, default_rpm=600, default_budget_inr=100)
ONLY_THE_GATEWAY = ServiceAccess({"gateway": GATEWAY_TOKEN})
ADDRESS = "/internal/eval/team"


@pytest.fixture
def database(server_port: int, request: pytest.FixtureRequest) -> Database:
    """A new database for every test, because the limits count everything in it."""
    database = create_database(server_port, f"hook_{abs(hash(request.node.name))}")
    migrate_forwards(database.migrator_address())
    return database


@pytest.fixture
def client(database: Database, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    for name, value in describe_environment(database).items():
        monkeypatch.setenv(name, value)

    async def fill_catalog() -> None:
        connections = connect(Settings())
        async with connections.platform.begin() as connection:
            await add_missing(connection, read_test_catalog("http://mock.example/v1"))
        await connections.close()

    asyncio.run(fill_catalog())
    connections = connect(Settings())
    hook = EvalTeams(connections.platform, LIMITS, "test")
    settings = GatewaySettings(connections.snapshot)
    with TestClient(create_internal_app(connections, ONLY_THE_GATEWAY, settings, hook)) as client:
        yield client


def create(client: TestClient, body: str = "", caller: str = "203.0.113.7") -> tuple[int, dict[str, Any]]:
    answer = client.post(ADDRESS, headers={**TOKEN, "X-Caller-Address": caller}, content=body)
    content: dict[str, Any] = answer.json()
    return answer.status_code, content


def read(database: Database, query: str) -> list[tuple[Any, ...]]:
    with database.transaction("control_platform") as platform:
        return platform.execute(query.encode()).fetchall()


def let_time_pass(database: Database, interval: str) -> None:
    """Make everything that the hook has done so far look older. Only the administrator can do this."""
    with database.connect("postgres") as administrator:
        administrator.execute(f"UPDATE audit.audit_log SET created_at = created_at - interval '{interval}'")  # noqa: S608
        administrator.execute(f"UPDATE control.teams SET created_at = created_at - interval '{interval}'")  # noqa: S608


EVERYTHING = """
SELECT teams.is_eval, teams.status, routes.name, budgets.period, budgets.limit_micro_inr, budgets.ceiling_micro_inr,
  policies.blocked_topics, policies.pii_mode, keys.uses, keys.rpm_limit, roles.name,
  round(extract(epoch FROM keys.expires_at - keys.created_at) / 86400)::int
FROM control.teams
JOIN control.routes ON routes.id = default_route_id
JOIN control.budgets ON budgets.team_id = teams.id
JOIN control.guardrail_policies AS policies ON policies.team_id = teams.id
JOIN control.cache_policies AS cache ON cache.team_id = teams.id AND cache.enabled -- the hook has no field for it
JOIN control.api_keys AS keys ON keys.team_id = teams.id
JOIN control.roles ON roles.id = keys.role_id
"""


@pytest.mark.parametrize(
    ("body", "budget", "rpm", "topics"),
    [
        ("", 100_000_000, 600, []),
        ('{"rpm": 5, "budget_inr": 0, "blocked_topics": ["politics", "50% off"]}', 0, 5, ["politics", "50% off"]),
        ('{"budget_inr": 0.1234567}', 123_456, 600, []),
    ],
)
def test_a_team_gets_what_was_asked_for(
    client: TestClient, database: Database, body: str, budget: int, rpm: int, topics: list[str]
) -> None:
    status, answer = create(client, body)

    assert (status, list(answer)) == (200, ["api_key"])
    assert read(database, EVERYTHING) == [
        (True, "active", "test", "total", budget, None, topics, "redact", ["models"], rpm, "Viewer", 7)
    ]
    assert read(database, "SELECT key_hash FROM control.api_keys") == [
        (hashlib.sha256(answer["api_key"].encode()).hexdigest(),)
    ]


def test_the_key_is_in_the_next_settings_and_nowhere_else(
    client: TestClient, database: Database, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    before = client.get("/internal/settings", headers=TOKEN).json()
    _, answer = create(client)
    after = client.get("/internal/settings", headers=TOKEN).json()

    [team] = [team for team in after["teams"] if team["is_test"]]
    [test_route] = [route for route in after["routes"] if route["name"] == "test"]
    assert (before["keys"], len(after["keys"])) == ([], 1)
    assert (after["keys"][0]["team_id"], team["default_route_id"]) == (team["id"], test_route["id"])
    log = read(database, "SELECT string_agg(after::text, ' ') FROM audit.audit_log")[0][0]
    assert answer["api_key"] not in log + caplog.text


def test_teams_of_tests_do_not_know_each_others_routes(client: TestClient, database: Database) -> None:
    for _ in range(2):
        assert create(client)[0] == 200
    with database.connect("postgres") as administrator:
        administrator.execute(
            """WITH made AS (
                 INSERT INTO control.routes (team_id, name, strategy)
                 SELECT id, 'secret-plan', 'cheapest' FROM control.teams WHERE is_eval RETURNING id, team_id
               )
               INSERT INTO control.route_targets (route_id, team_id, model_id, weight, position)
               SELECT made.id, made.team_id, models.id, 1, 1 FROM made, control.models
               WHERE models.alias = 'mock-a-ok'"""
        )
    known = """SELECT teams.id = things.team_id, things.name FROM control.teams
               CROSS JOIN control.known_things(teams.id) AS known (id) JOIN control.things ON things.id = known.id
               WHERE teams.is_eval AND things.name IN ('secret-plan', 'mock-a-ok', 'test') ORDER BY 1, 2"""
    with database.connect("postgres") as administrator:
        rows = administrator.execute(known.encode()).fetchall()
    # Each of the two knows its own route, and what the Platform team offers for tests.
    assert rows == [(False, "mock-a-ok")] * 2 + [(False, "test")] * 2 + [(True, "secret-plan")] * 2


def test_nobody_may_store_the_answer(client: TestClient) -> None:
    answer = client.post(ADDRESS, headers={**TOKEN, "X-Caller-Address": "203.0.113.7"})

    assert answer.headers["Cache-Control"] == "no-store"


def test_one_address_can_do_only_so_much(client: TestClient, database: Database) -> None:
    assert [create(client)[0] for _ in range(4)] == [200, 200, 200, 429]
    let_time_pass(database, "61 seconds")
    assert [create(client)[0] for _ in range(3)] == [200, 200, 429]  # five in one day
    let_time_pass(database, "1 day")
    assert create(client)[0] == 200


def test_a_refusal_says_when_to_come_back(client: TestClient, database: Database) -> None:
    for _ in range(3):
        create(client)
    answer = client.post(ADDRESS, headers={**TOKEN, "X-Caller-Address": "203.0.113.7"})

    assert (answer.status_code, answer.headers["Retry-After"]) == (429, "60")
    assert answer.json() == {"message": "Too many test teams in one minute from your address.", "field": None}
    assert read(database, "SELECT count(*) FROM control.teams WHERE is_eval") == [(3,)]


def test_other_addresses_go_on_until_the_limit_for_all(client: TestClient) -> None:
    callers = ["203.0.113.7", "203.0.113.8"] * 3 + ["198.51.100.1", "198.51.100.2"]

    assert [create(client, caller=caller)[0] for caller in callers] == [200] * 7 + [429]


def test_with_ipv6_a_whole_network_is_one_caller(client: TestClient) -> None:
    same_network = [f"2001:db8:0:1::{number}" for number in range(1, 5)]

    assert [create(client, caller=caller)[0] for caller in same_network] == [200, 200, 200, 429]
    assert create(client, caller="2001:db8:0:2::1")[0] == 200


def test_the_limit_holds_when_all_come_at_once(client: TestClient) -> None:
    with ThreadPoolExecutor(12) as pool:
        statuses = list(pool.map(lambda _: create(client)[0], range(12)))

    assert sorted(statuses) == [200] * 3 + [429] * 9


def test_old_teams_are_disabled(client: TestClient, database: Database) -> None:
    create(client)
    let_time_pass(database, "6 days 23 hours")
    create(client)
    assert read(database, "SELECT count(*) FROM control.teams WHERE status = 'disabled'") == [(0,)]
    let_time_pass(database, "1 hour 1 minute")
    create(client)

    statuses = read(database, "SELECT status FROM control.teams WHERE is_eval ORDER BY created_at")
    assert [status for (status,) in statuses] == ["disabled", "active", "active"]
    assert read(database, "SELECT count(*) FROM audit.audit_log WHERE action = 'team.disabled'") == [(1,)]
    assert read(database, "SELECT status FROM control.teams WHERE is_platform") == [("active",)]


def test_a_wrong_wish_changes_nothing(client: TestClient, database: Database) -> None:
    status, answer = create(client, '{"rpm": 0}')

    assert (status, answer["field"]) == (400, "rpm")
    assert read(database, "SELECT count(*) FROM control.teams WHERE is_eval") == [(0,)]


def test_only_the_gateway_may_ask(client: TestClient) -> None:
    answer = client.post(ADDRESS, headers={"X-Caller-Address": "203.0.113.7"})

    assert answer.status_code == 401


def test_switched_off_there_is_no_such_address(client: TestClient, database: Database) -> None:
    connections = connect(Settings())
    app = create_internal_app(connections, ONLY_THE_GATEWAY, GatewaySettings(connections.snapshot))

    answer = TestClient(app).post(ADDRESS, headers={**TOKEN, "X-Caller-Address": "203.0.113.7"})

    assert answer.status_code == 404
