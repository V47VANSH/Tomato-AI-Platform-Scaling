"""What a gateway is told. Too much, and a revoked key works. Too little, and a team is locked out."""

import asyncio
import base64
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import jsonschema
import psycopg
import pytest
from control_plane.api.service_access import ServiceAccess
from control_plane.apps import create_internal_app
from control_plane.database.connection import connect
from control_plane.database.migrate import migrate_forwards
from control_plane.domain.checks import GuardrailCheck, PolicyCondition, to_store
from control_plane.domain.passes import PassKeys
from control_plane.domain.route_rules import Rules
from control_plane.services.gateway_settings import GatewaySettings
from control_plane.settings import Settings
from fastapi.testclient import TestClient

from .teams import Team, insert, insert_key
from .throwaway_server import (
    ENCRYPTION_KEY,
    GATEWAY_TOKEN,
    REPOSITORY,
    Database,
    create_database,
    describe_environment,
    make_settings,
)

PASS_KEYS = PassKeys(ENCRYPTION_KEY).describe()
TOKEN = {"Authorization": f"Bearer {GATEWAY_TOKEN}"}
IN_AN_HOUR = datetime.now(UTC) + timedelta(hours=1)
AN_HOUR_AGO = datetime.now(UTC) - timedelta(hours=1)


@pytest.fixture(scope="module")
def database(server_port: int) -> Database:
    """A database of its own, because these tests look at everything in it."""
    database = create_database(server_port, "snapshot")
    migrate_forwards(database.migrator_address())
    with database.transaction("control_platform") as platform:
        provider = insert(
            platform,
            """INSERT INTO control.providers (name, kind, base_url, credential_env)
               VALUES ('groq', 'openai_format', 'https://groq.example/v1', 'GROQ_API_KEY') RETURNING id""",
        )
        model = insert(
            platform,
            """INSERT INTO control.models (provider_id, alias, upstream_name, context_window, quality_score)
               VALUES (%s, 'large', 'openai/large', 131072, 0.8) RETURNING id""",
            provider,
        )
        route = insert(
            platform, "INSERT INTO control.routes (name, strategy) VALUES ('default', 'cheapest') RETURNING id"
        )
        platform.execute(
            "INSERT INTO control.model_prices VALUES (default, %s, 3, 7, 92, 'https://old.example', '2026-01-01')",
            [model],
        )
        platform.execute(
            "INSERT INTO control.model_prices VALUES (default, %s, 4, 8, 92, 'https://new.example', '2026-02-01')",
            [model],
        )
        platform.execute("INSERT INTO control.route_targets VALUES (%s, NULL, %s, 1, 5)", [route, model])
    return database


@pytest.fixture
def client(database: Database, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    for name, value in describe_environment(database).items():
        monkeypatch.setenv(name, value)
    connections = connect(Settings())
    access = ServiceAccess({"gateway": GATEWAY_TOKEN, "agents": "another"})
    app = create_internal_app(connections, access, GatewaySettings(connections.snapshot, PASS_KEYS))
    with TestClient(app) as client:
        yield client


def read(client: TestClient) -> dict[str, Any]:
    answer = client.get("/internal/settings", headers=TOKEN)
    assert answer.status_code == 200
    snapshot: dict[str, Any] = answer.json()
    return snapshot


def find(rows: list[dict[str, Any]], wanted: uuid.UUID) -> dict[str, Any] | None:
    return next((row for row in rows if row["id"] == str(wanted)), None)


def change(database: Database, statement: str, *values: object) -> None:
    """Change something with the rights of the platform."""
    with database.transaction("control_platform") as platform:
        assert platform.execute(statement.encode(), values).rowcount == 1


# Asking


def share_a_tool(database: Database, team: Team) -> None:
    """Approve the tool that every team of these tests has, and put it into a virtual server."""
    approver = uuid.uuid4()
    with database.transaction("control_platform") as platform:
        platform.execute("INSERT INTO control.users VALUES (%s, %s, 'Mina')", [approver, f"{approver}@example.com"])
        server = insert(
            platform,
            "UPDATE control.tool_servers SET approved_by = %s WHERE team_id = %s RETURNING id",
            *(approver, team.id),
        )
        tool = insert(
            platform,
            "UPDATE control.tools SET approved_by = %s, enabled = true WHERE server_id = %s RETURNING id",
            *(approver, server),
        )
    with database.transaction("control_app", team.id, team.person) as app:
        virtual = insert(
            app,
            """INSERT INTO control.tool_servers (team_id, name, kind, prepared_by)
               VALUES (%s, %s, 'virtual', %s) RETURNING id""",
            *(team.id, f"v-{uuid.uuid4().hex}", team.person),
        )
        app.execute("INSERT INTO control.virtual_tools VALUES (%s, %s, 'order')", [virtual, tool])


def share_knowledge(database: Database, team: Team) -> uuid.UUID:
    """A confidential base, and a public one with a document out of it. Returns the second."""
    add = """INSERT INTO knowledge.bases (team_id, name, is_combined, data_level, created_by)
             VALUES (%s, %s, %s, %s, %s) RETURNING id"""
    with database.transaction("control_app", team.id, team.person) as app:
        home = insert(app, add, *(team.id, f"kb-{uuid.uuid4().hex}", False, "confidential", team.person))
        combined = insert(app, add, *(team.id, f"kc-{uuid.uuid4().hex}", True, "public", team.person))
        document = insert(
            app,
            "INSERT INTO knowledge.documents (base_id, team_id, name) VALUES (%s, %s, 'Rules') RETURNING id",
            *(home, team.id),
        )
        app.execute("INSERT INTO knowledge.chosen_documents VALUES (%s, %s)", [combined, document])
    return combined


def add_an_agent(database: Database, team: Team, **changes: object) -> uuid.UUID:
    name = f"a-{uuid.uuid4().hex}"
    with database.transaction("control_app", team.id, team.person) as app:
        agent = insert(
            app,
            "INSERT INTO control.applications (team_id, name, data_level) VALUES (%s, %s, 'confidential') RETURNING id",
            *(team.id, name),
        )
        columns = {"id": agent, "team_id": team.id, "name": name, "title": "A", "role_id": team.role, **changes}
        app.execute(
            f"INSERT INTO control.agents ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})",  # noqa: S608
            list(columns.values()),
        )
    return agent


def add_a_prompt(database: Database, team: Team) -> None:
    with database.transaction("control_app", team.id, team.person) as app:
        prompt = insert(
            app, "INSERT INTO control.prompts (team_id, name) VALUES (%s, %s) RETURNING id", team.id, uuid.uuid4().hex
        )
        version = insert(
            app,
            """INSERT INTO control.prompt_versions (
                 prompt_id, team_id, number, messages, variables, model, temperature, max_tokens, answer_schema,
                 created_by
               ) VALUES (%s, %s, 1, '[{"role": "system", "content": "Help {{who}}."}]',
                 '[{"name": "who", "usual": null}]', 'fast', 0.2, 50, '{"type": "object"}', %s) RETURNING id""",
            *(prompt, team.id, team.person),
        )
        app.execute(
            """INSERT INTO control.prompt_labels (prompt_id, team_id, label, version_id, changed_by)
               VALUES (%s, %s, 'test', %s, %s)""",
            [prompt, team.id, version, team.person],
        )


def test_knowledge_is_there_until_it_is_switched_off(client: TestClient, database: Database, team_a: Team) -> None:
    base = share_knowledge(database, team_a)
    assert find(read(client)["tool_servers"], base) is not None
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        app.execute("UPDATE knowledge.bases SET enabled = false WHERE id = %s", [base])
    assert find(read(client)["tool_servers"], base) is None


def test_an_agent_is_there_until_it_is_switched_off(client: TestClient, database: Database, team_a: Team) -> None:
    agent = add_an_agent(database, team_a)
    add_an_agent(database, team_a, runs_elsewhere=True)  # comes with a key, and not with a pass

    def ours() -> list[Any]:
        return [one for one in read(client)["agents"] if one["team_id"] == str(team_a.id)]

    [found] = ours()
    assert (found["id"], found["role_id"], found["data_level"]) == (str(agent), str(team_a.role), "confidential")
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        app.execute("UPDATE control.applications SET disabled_at = now() WHERE id = %s", [agent])
    assert ours() == []


def test_a_snapshot_follows_the_contract(client: TestClient, database: Database, team_a: Team) -> None:
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        insert_key(
            app,
            team_a.id,
            owner_kind="person",
            owner_user_id=team_a.person,
            expires_at=IN_AN_HOUR,
            environment="development",
        )
        checks = json.dumps(to_store([GuardrailCheck.model_validate({"kind": "words", "values": ["Basil"]})]))
        group = insert(
            app,
            "INSERT INTO control.guardrail_groups (team_id, name, checks) VALUES (%s, 'words', %s) RETURNING id",
            *(team_a.id, checks),
        )
        condition = PolicyCondition.model_validate({"about": "person", "values": [str(team_a.person)]})
        app.execute(
            """INSERT INTO control.policies (team_id, name, group_id, places, only_for)
               VALUES (%s, 'No Basil', %s, '{question,answer}', %s)""",
            [team_a.id, group, json.dumps(to_store([condition]))],
        )
        app.execute(
            """INSERT INTO control.tool_rules (team_id, name, outcome, tools, effects, arguments, only_for)
               VALUES (%s, 'Refunds', 'ask', '{shop/*}', '{write}', %s, %s)""",
            [
                team_a.id,
                json.dumps([{"name": "amount", "is": "over", "value": "500"}]),
                json.dumps(to_store([condition])),
            ],
        )
    base = share_knowledge(database, team_a)
    add_an_agent(database, team_a)
    add_a_prompt(database, team_a)
    rules = {
        **{"tries": 1, "pause_ms": 250, "first_word_ms": 5000, "go_on_after": [400], "is_never_stand_in": True},
        **{"settings": {"temperature": 0.2, "seed": 7}, "headers": {"X-Region": "south"}},
        "only_for": [
            {"about": "label", "label": "region", "values": ["south"]},
            {"about": "application", "values": ["support"]},
        ],
    }
    stored = Rules.model_validate(rules).to_store()
    assert stored == rules  # all that a rule can say is in this test
    assert stored.keys() == Rules.model_fields.keys()
    change(database, "UPDATE control.route_targets SET rules = %s", json.dumps(stored))
    share_a_tool(database, team_a)
    schema = json.loads((REPOSITORY / "contracts/settings.v1.schema.json").read_text(encoding="utf-8"))

    snapshot = read(client)
    change(database, "UPDATE control.route_targets SET rules = NULL")

    assert [target["rules"] for route in snapshot["routes"] for target in route["targets"]] == [rules]

    checker = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
    assert list(checker.iter_errors(snapshot)) == []
    assert [policy["team_ids"] for policy in snapshot["policies"]] == [[str(team_a.id)]]
    assert [rule["team_ids"] for rule in snapshot["tool_rules"]] == [[str(team_a.id)]]
    combined = find(snapshot["tool_servers"], base)
    assert combined is not None
    assert combined["result_level"] == "confidential"  # as sensitive as what is in it
    assert all(snapshot.values())  # no list is empty, or the line above would prove little


def test_only_newer_settings_are_sent(client: TestClient, database: Database, team_a: Team) -> None:
    first = client.get("/internal/settings", headers=TOKEN)
    mine = {**TOKEN, "If-None-Match": first.headers["ETag"]}

    nothing_newer = client.get("/internal/settings", headers=mine)
    change(database, "UPDATE control.teams SET name = 'New' WHERE id = %s", team_a.id)
    newer = client.get("/internal/settings", headers=mine)

    assert first.headers["ETag"] == f'"{first.json()["version"]}"'
    assert (nothing_newer.status_code, nothing_newer.content) == (304, b"")
    assert newer.status_code == 200
    assert newer.json()["version"] != first.json()["version"]
    assert newer.headers["ETag"] == f'"{newer.json()["version"]}"'


def test_other_pass_keys_are_newer_settings(database: Database) -> None:
    """The database knows nothing of them. Gateways must notice all the same when we start with another signing key."""

    async def read_versions() -> list[uuid.UUID]:
        connections = connect(make_settings(database))
        both = [*PASS_KEYS, *PassKeys(base64.b64encode(b"n" * 32).decode()).describe()]
        found = []
        for keys in (PASS_KEYS, both, both[::-1], (), PASS_KEYS):
            settings = GatewaySettings(connections.snapshot, keys)
            newest = await settings.get_newest()
            assert newest.version == await settings.read_version()
            assert json.loads(newest.document)["pass_keys"] == list(keys)
            assert json.loads(newest.document)["version"] == str(newest.version)
            found.append(newest.version)
        await connections.close()
        return found

    *versions, again = asyncio.run(read_versions())
    assert len(set(versions)) == 4
    assert again == versions[0]


@pytest.mark.parametrize(("header", "status"), [({}, 401), ({"Authorization": "Bearer another"}, 403)])
def test_only_the_gateway_may_ask(client: TestClient, header: dict[str, str], status: int) -> None:
    answer = client.get("/internal/settings", headers=header)

    assert answer.status_code == status
    assert "version" not in answer.text


# Models and routes


def test_models_and_shared_routes(client: TestClient) -> None:
    snapshot = read(client)

    assert snapshot["providers"] == [
        {
            **{"name": "groq", "format": "openai_format", "base_url": "https://groq.example/v1"},
            **{"is_test": False, "is_custom": False, "data_level": "internal"},
            **{"credential_env": "GROQ_API_KEY", "credential_sealed": None, "headers_sealed": None},
        }
    ]
    [model] = snapshot["models"]
    assert (model["name"], model["provider"], model["upstream_name"]) == ("large", "groq", "openai/large")
    assert (model["context_window"], model["quality"]) == (131072, 0.8)
    assert (model["input_price"], model["output_price"]) == (4, 8)  # the newer of its two prices
    assert (model["cache_read_price"], model["cache_write_price"]) == (4, 4)  # nobody gave one, so it is that of input
    [default] = [route for route in snapshot["routes"] if route["team_id"] is None]
    assert (default["name"], default["strategy"]) == ("default", "cheapest")
    assert default["targets"] == [{"model": "large", "weight": 5, "ends_at": None, "rules": None}]


@pytest.mark.parametrize(
    ("statement", "undo", "providers_left"),
    [
        (
            "UPDATE control.providers SET enabled = false WHERE name = 'groq'",
            "UPDATE control.providers SET enabled = true WHERE name = 'groq'",
            0,
        ),
        (
            "UPDATE control.models SET enabled = false WHERE alias = 'large'",
            "UPDATE control.models SET enabled = true WHERE alias = 'large'",
            1,
        ),
    ],
)
def test_what_is_switched_off_disappears_also_from_routes(
    client: TestClient, database: Database, statement: str, undo: str, providers_left: int
) -> None:
    change(database, statement)
    try:
        snapshot = read(client)
    finally:
        change(database, undo)

    assert (len(snapshot["providers"]), snapshot["models"]) == (providers_left, [])
    assert all(route["targets"] == [] for route in snapshot["routes"])


def test_a_model_without_a_price_is_left_out(client: TestClient, database: Database) -> None:
    with database.transaction("control_platform") as platform:
        platform.execute(
            """INSERT INTO control.models (provider_id, alias, upstream_name, context_window)
               SELECT id, 'free', 'free', 1000 FROM control.providers"""
        )
        platform.execute(
            """INSERT INTO control.route_targets
               SELECT routes.id, NULL, models.id, 2, 1 FROM control.routes, control.models
               WHERE routes.name = 'default' AND alias = 'free'"""
        )

    snapshot = read(client)

    assert [model["name"] for model in snapshot["models"]] == ["large"]
    [default] = [route for route in snapshot["routes"] if route["team_id"] is None]
    assert default["targets"] == [{"model": "large", "weight": 5, "ends_at": None, "rules": None}]


def test_targets_keep_the_order_of_the_team(client: TestClient, database: Database, team_a: Team) -> None:
    with database.transaction("control_platform") as platform:
        second = insert(
            platform,
            """INSERT INTO control.models (provider_id, alias, upstream_name, context_window)
               SELECT id, 'small', 'small', 1000 FROM control.providers RETURNING id""",
        )
        platform.execute(
            "INSERT INTO control.model_prices VALUES (default, %s, 1, 1, 92, 'https://a.example', '2026-01-01')",
            [second],
        )
        large = platform.execute("SELECT id FROM control.models WHERE alias = 'large'").fetchone()
        assert large is not None
    with database.transaction("control_app", team_a.id) as app:
        for model, position in ((large[0], 2), (second, 1)):
            app.execute(
                "INSERT INTO control.route_targets VALUES (%s, %s, %s, %s, 1)",
                [team_a.route, team_a.id, model, position],
            )
        app.execute(
            "UPDATE control.routes SET shadow_model_id = %s, shadow_percent = 5 WHERE id = %s", [second, team_a.route]
        )
    try:
        route = find(read(client)["routes"], team_a.route)
    finally:
        change(database, "UPDATE control.models SET enabled = false WHERE alias = 'small'")
    without = find(read(client)["routes"], team_a.route)

    assert route is not None
    assert (route["team_id"], route["name"]) == (str(team_a.id), "chat")
    assert [target["model"] for target in route["targets"]] == ["small", "large"]
    assert route["shadow"] == {"model": "small", "percent": 5, "ends_at": None}
    assert without is not None
    assert without["shadow"] is None  # a model that is switched off gets no copies


# Teams


def test_a_team_without_a_choice_uses_the_shared_default_route(
    client: TestClient, database: Database, team_a: Team, team_b: Team
) -> None:
    change(database, "UPDATE control.teams SET default_route_id = %s WHERE id = %s", team_b.route, team_b.id)

    snapshot = read(client)

    [shared] = [route["id"] for route in snapshot["routes"] if route["team_id"] is None]
    of_a, of_b = find(snapshot["teams"], team_a.id), find(snapshot["teams"], team_b.id)
    assert of_a is not None
    assert of_b is not None
    assert (of_a["default_route_id"], of_a["is_test"]) == (shared, False)
    assert (of_b["default_route_id"], of_b["is_test"]) == (str(team_b.route), False)


def test_every_budget_of_a_team_and_only_its_own(
    client: TestClient, database: Database, team_a: Team, team_b: Team
) -> None:
    with database.transaction("control_app", team_a.id) as app:
        app.execute("INSERT INTO control.budgets (team_id, period, limit_tokens) VALUES (%s, 'day', 0)", [team_a.id])

    teams = read(client)["teams"]

    of_a, of_b = find(teams, team_a.id), find(teams, team_b.id)
    assert of_a is not None
    assert of_b is not None
    in_money = {"period": "month", "limit_micro_inr": 5_000_000, "limit_tokens": None}
    # 0 tokens must not turn into "no limit" on the way
    assert of_a["budgets"] == [{"period": "day", "limit_micro_inr": None, "limit_tokens": 0}, in_money]
    assert of_b["budgets"] == [in_money]


def test_the_guardrails_of_a_team(client: TestClient, database: Database, team_a: Team, team_b: Team) -> None:
    with database.transaction("control_app", team_a.id) as app:
        app.execute(
            """UPDATE control.guardrail_policies
               SET pii_mode = 'block', blocked_topics = '["politics", "चुनाव"]', schema_repair = false"""
        )

    teams = read(client)["teams"]

    def guardrails(team: Team) -> tuple[object, ...]:
        row = find(teams, team.id)
        assert row is not None
        return row["pii_mode"], row["blocked_topics"], row["schema_repair"]

    assert guardrails(team_a) == ("block", ["politics", "चुनाव"], False)
    assert guardrails(team_b) == ("redact", [], True)


def test_a_team_without_budget_and_guardrails_is_still_protected(client: TestClient, database: Database) -> None:
    with database.transaction("control_platform") as platform:
        team = insert(platform, "INSERT INTO control.teams (slug, name) VALUES ('bare', 'Bare') RETURNING id")

    row = find(read(client)["teams"], team)

    assert row is not None
    assert row["budgets"] == []
    assert (row["pii_mode"], row["blocked_topics"], row["schema_repair"]) == ("redact", [], True)


@pytest.mark.parametrize(
    "topics", ["[7]", '["politics", null]', '[["politics"]]', '[{"name": "politics"}]', '"politics"']
)
def test_a_topic_that_is_no_text_is_not_stored(database: Database, team_a: Team, topics: str) -> None:
    """One such row would keep new settings from every team."""
    with pytest.raises(psycopg.errors.CheckViolation), database.transaction("control_app", team_a.id) as app:
        app.execute("UPDATE control.guardrail_policies SET blocked_topics = %s", [topics])


def test_a_disabled_team_disappears_with_its_routes_and_keys(
    client: TestClient, database: Database, team_a: Team, team_b: Team
) -> None:
    change(database, "UPDATE control.teams SET status = 'disabled' WHERE id = %s", team_a.id)

    snapshot = read(client)

    for name, of_a, of_b in (
        ("teams", team_a.id, team_b.id),
        ("routes", team_a.route, team_b.route),
        ("keys", team_a.key, team_b.key),
    ):
        assert find(snapshot[name], of_a) is None
        assert find(snapshot[name], of_b) is not None


def test_a_role_comes_with_its_permissions_even_with_none(client: TestClient, database: Database, team_a: Team) -> None:
    with database.transaction("control_app", team_a.id) as app:
        empty = insert(app, "INSERT INTO control.roles (team_id, name) VALUES (%s, 'Empty') RETURNING id", team_a.id)

    roles = read(client)["roles"]

    assert find(roles, team_a.role) == {"id": str(team_a.role), "permissions": ["usage.read"]}
    assert find(roles, empty) == {"id": str(empty), "permissions": []}


# Keys


def test_an_applications_key(client: TestClient, database: Database, team_a: Team) -> None:
    digest = "ab" * 32
    with database.transaction("control_app", team_a.id) as app:
        key = insert_key(app, team_a.id, role_id=team_a.role, key_hash=digest, uses=["models", "tools"])

    found = find(read(client)["keys"], key)
    assert found is not None
    assert found.pop("access") > 0  # which list it is says nothing (test_access.py)
    assert found == {
        "id": str(key),
        "hash": digest,
        "team_id": str(team_a.id),
        "role_id": str(team_a.role),
        "owner_kind": "application",
        "actor_id": str(key),
        "application": "support-chat",
        "environment": "production",
        "uses": ["models", "tools"],
        "rpm_limit": None,
        "expires_at": None,
        "data_level": None,
        "keeps_texts": True,
        "networks": [],
    }


def test_a_keys_limit(client: TestClient, database: Database, team_a: Team) -> None:
    with database.transaction("control_app", team_a.id) as app:
        key = insert_key(app, team_a.id, role_id=team_a.role, rpm_limit=7)

    row = find(read(client)["keys"], key)

    assert row is not None
    assert row["rpm_limit"] == 7


@pytest.mark.parametrize(
    ("changes", "is_sent"),
    [
        ({"expires_at": IN_AN_HOUR}, True),
        ({"expires_at": AN_HOUR_AGO}, False),
        ({"revoked_at": AN_HOUR_AGO}, False),
        ({"revoked_at": AN_HOUR_AGO, "expires_at": IN_AN_HOUR}, False),
    ],
)
def test_keys_that_have_ended_are_left_out(
    client: TestClient, database: Database, team_a: Team, changes: dict[str, object], is_sent: bool
) -> None:
    with database.transaction("control_app", team_a.id) as app:
        key = insert_key(app, team_a.id, role_id=team_a.role, **changes)

    assert (find(read(client)["keys"], key) is not None) == is_sent


def test_a_persons_key_follows_the_person(client: TestClient, database: Database, team_a: Team) -> None:
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        key = insert_key(app, team_a.id, owner_kind="person", owner_user_id=team_a.person, expires_at=IN_AN_HOUR)
        other_role = insert(app, "INSERT INTO control.roles (team_id, name) VALUES (%s, 'O') RETURNING id", team_a.id)

    def find_role() -> str | None:
        row = find(read(client)["keys"], key)
        return None if row is None else str(row["role_id"])

    assert find_role() == str(team_a.role)

    change(database, "UPDATE control.team_members SET role_id = %s WHERE team_id = %s", other_role, team_a.id)
    assert find_role() == str(other_role)

    change(database, "UPDATE control.users SET disabled_at = now() WHERE id = %s", team_a.person)
    assert find_role() is None

    change(database, "UPDATE control.users SET disabled_at = NULL WHERE id = %s", team_a.person)
    change(database, "DELETE FROM control.team_members WHERE team_id = %s", team_a.id)
    assert find_role() is None


def test_who_may_come_with_a_pass(client: TestClient, database: Database, team_a: Team, team_b: Team) -> None:
    """With the role of this moment. Without it, a colleague who left would keep the playground."""

    def find_member(team: Team) -> list[dict[str, Any]]:
        found = [one for one in read(client)["members"] if (one["person_id"], one["team_id"]) == (person, str(team.id))]
        return [{name: value for name, value in one.items() if name != "access"} for one in found]

    person = str(team_a.person)
    expected = {"team_id": str(team_a.id), "person_id": person, "role_id": str(team_a.role), "rpm_limit": 60}
    assert (find_member(team_a), find_member(team_b)) == ([expected], [])

    with database.transaction("control_app", team_a.id) as app:
        role = insert(app, "INSERT INTO control.roles (team_id, name) VALUES (%s, 'New') RETURNING id", team_a.id)
        app.execute("UPDATE control.team_members SET role_id = %s WHERE user_id = %s", [role, team_a.person])
    assert find_member(team_a) == [expected | {"role_id": str(role)}]

    change(database, "UPDATE control.users SET disabled_at = now() WHERE id = %s", team_a.person)
    assert find_member(team_a) == []
    change(database, "UPDATE control.users SET disabled_at = NULL WHERE id = %s", team_a.person)
    change(database, "UPDATE control.teams SET status = 'disabled' WHERE id = %s", team_a.id)
    assert find_member(team_a) == []
    change(database, "UPDATE control.teams SET status = 'active' WHERE id = %s", team_a.id)
    assert len(find_member(team_a)) == 1
    with database.transaction("control_app", team_a.id) as app:
        app.execute("DELETE FROM control.team_members WHERE user_id = %s", [team_a.person])
    assert find_member(team_a) == []


def test_without_a_default_route_nothing_half_finished_is_sent(
    client: TestClient, database: Database, team_a: Team
) -> None:
    """A gateway refuses a snapshot that does not fit together, so a team without a route must be left out whole."""
    change(database, "UPDATE control.routes SET name = 'renamed' WHERE name = 'default'")
    try:
        snapshot = read(client)
    finally:
        change(database, "UPDATE control.routes SET name = 'default' WHERE name = 'renamed'")

    assert find(snapshot["teams"], team_a.id) is None
    assert find(snapshot["keys"], team_a.key) is None
    assert find(snapshot["routes"], team_a.route) is None


# Keep this the last one: it leaves its model behind, because a price can never be deleted.
def test_a_route_of_the_pretend_provider_has_its_models_and_only_test_teams_may_use_it(
    client: TestClient, database: Database, team_a: Team
) -> None:
    with database.transaction("control_platform") as platform:
        provider = insert(
            platform,
            """INSERT INTO control.providers (name, kind, base_url, is_test)
               VALUES ('mock', 'openai_format', 'http://mock-provider:8900/v1', true) RETURNING id""",
        )
        model = insert(
            platform,
            """INSERT INTO control.models (provider_id, alias, upstream_name, context_window)
               VALUES (%s, 'mock-ok', 'mock-ok', 1000) RETURNING id""",
            provider,
        )
        platform.execute(
            """INSERT INTO control.model_prices (model_id, input_micro_inr_per_mtok, output_micro_inr_per_mtok,
                 usd_inr_rate, source_url, effective_from)
               VALUES (%s, 1, 1, 90, 'https://mock.example', now())""",
            (model,),
        )
        route = insert(platform, "INSERT INTO control.routes (name, strategy) VALUES ('test', 'cheapest') RETURNING id")
        platform.execute(
            "INSERT INTO control.route_targets (route_id, model_id, weight, position) VALUES (%s, %s, 1, 1)",
            (route, model),
        )
    snapshot = read(client)

    [test] = [route for route in snapshot["routes"] if route["name"] == "test"]
    assert [target["model"] for target in test["targets"]] == ["mock-ok"]
    assert not {"test", "mock-ok"} & {thing["name"] for thing in snapshot["everyone"]}
