"""Teams for the tests, made with the same rights our services will have."""

import uuid
from dataclasses import dataclass

import psycopg

from .throwaway_server import Database


@dataclass
class Team:
    """A team with one person, one role and one route of its own, and one application with a key."""

    id: uuid.UUID
    person: uuid.UUID
    role: uuid.UUID
    route: uuid.UUID
    application: uuid.UUID  # "support-chat"
    key: uuid.UUID


def create_team(database: Database) -> Team:
    """Create a team with the same rights our services will have: the platform makes it, and the team does the rest."""
    unique = uuid.uuid4().hex
    person = uuid.uuid4()
    with database.transaction("control_platform") as platform:
        platform.execute("INSERT INTO control.users VALUES (%s, %s, 'Asha')", [person, f"{unique}@example.com"])
        team = insert(platform, "INSERT INTO control.teams (slug, name) VALUES (%s, %s) RETURNING id", unique, unique)

    with database.transaction("control_app", team) as app:
        role = insert(app, "INSERT INTO control.roles (team_id, name) VALUES (%s, 'Tester') RETURNING id", team)
        app.execute("INSERT INTO control.role_permissions VALUES (%s, %s, 'usage.read')", [role, team])
        app.execute("INSERT INTO control.team_members VALUES (%s, %s, %s)", [team, person, role])
        route = insert(
            app,
            "INSERT INTO control.routes (team_id, name, strategy) VALUES (%s, 'chat', 'cheapest') RETURNING id",
            team,
        )
        application = find_or_insert_application(app, team, "support-chat")
        key = insert_key(app, team, role_id=role)
        app.execute(
            "INSERT INTO control.budgets (team_id, period, limit_micro_inr) VALUES (%s, 'month', 5000000)", [team]
        )
        app.execute("INSERT INTO control.guardrail_policies (team_id) VALUES (%s)", [team])
        app.execute("INSERT INTO control.cache_policies (team_id) VALUES (%s)", [team])
        group = insert(
            app,
            """INSERT INTO control.guardrail_groups (team_id, name, checks)
               VALUES (%s, 'usual', '[{"kind": "secrets"}]') RETURNING id""",
            team,
        )
        app.execute(
            """INSERT INTO control.policies (team_id, name, group_id, places, is_on)
               VALUES (%s, 'Usual', %s, '{question}', false)""",
            [team, group],
        )
        app.execute(
            """INSERT INTO control.false_alarms (team_id, request_id, policy_id, marked_by)
               VALUES (%s, %s, %s, %s)""",
            [team, uuid.uuid4(), uuid.uuid4(), person],
        )
        app.execute(
            """INSERT INTO control.limits (team_id, name, for_each, period, limit_requests, only_warns)
               VALUES (%s, 'Usual', 'together', 'total', 1000000, true)""",
            [team],
        )
        app.execute(
            """INSERT INTO control.alert_channels (team_id, name, kind, address_sealed, host)
               VALUES (%s, 'Usual', 'webhook', 'x', 'models.example')""",
            [team],
        )
    with database.transaction("control_platform") as platform:
        platform.execute(
            """INSERT INTO control.alerts (team_id, name, period, counter, what, percent, used, allowed)
               VALUES (%s, '', 'month', %s, 'money', 75, 75, 100)""",
            [team, str(team)],
        )
    with database.transaction("control_app", team, person) as app:
        server = insert(
            app,
            """INSERT INTO control.tool_servers (team_id, name, kind, url, prepared_by)
               VALUES (%s, %s, 'remote', 'https://models.example/mcp', %s) RETURNING id""",
            *(team, f"orders-{unique}", person),
        )
        app.execute(
            """INSERT INTO control.tools (server_id, name, input_schema, prepared_by)
               VALUES (%s, 'find_order', '{"type": "object"}', %s)""",
            [server, person],
        )
    return Team(team, person, role, route, application, key)


def insert(connection: psycopg.Connection, statement: str, *values: object) -> uuid.UUID:
    """Run an INSERT that ends with "RETURNING id"."""
    row = connection.execute(statement.encode(), values).fetchone()
    assert row is not None
    assert isinstance(row[0], uuid.UUID)
    return row[0]


def find_or_insert_application(connection: psycopg.Connection, team: uuid.UUID, name: str) -> uuid.UUID:
    connection.execute(
        "INSERT INTO control.applications (team_id, name) VALUES (%s, %s) ON CONFLICT DO NOTHING", [team, name]
    )
    row = connection.execute(
        "SELECT id FROM control.applications WHERE team_id = %s AND name = %s", [team, name]
    ).fetchone()
    assert row is not None
    assert isinstance(row[0], uuid.UUID)
    return row[0]


def insert_key(connection: psycopg.Connection, team: uuid.UUID, **changes: object) -> uuid.UUID:
    """Insert an ordinary application key, with some columns changed. Its application is made if the team has none."""
    columns: dict[str, object] = {
        "team_id": team,
        "owner_kind": "application",
        "name": "chat",
        "prefix": "tmt_Test",
        "key_hash": uuid.uuid4().hex * 2,
        "uses": ["models"],
        "application": "support-chat",
        "environment": "production",
        **changes,
    }
    if columns["owner_kind"] == "application":
        columns["application_id"] = find_or_insert_application(connection, team, str(columns["application"]))
    names = ", ".join(columns)
    places = ", ".join(["%s"] * len(columns))
    return insert(
        connection,
        f"INSERT INTO control.api_keys ({names}) VALUES ({places}) RETURNING id",  # noqa: S608
        *columns.values(),
    )
