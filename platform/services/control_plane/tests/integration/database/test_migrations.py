"""Migrations must run forwards and backwards on an empty database, and end where they began."""

import uuid

import psycopg
import pytest
from alembic import command
from control_plane.database import migrate, users
from control_plane.database.migrate import History, create_config, migrate_back_to_nothing, migrate_forwards
from control_plane.database.users import FUNCTION_OWNER, MIGRATOR, SERVICES, Layout, prepare_server

from .test_traces import add as add_traces
from .test_traces import read, trace
from .throwaway_server import Database, create_database

# Everything that a migration can create in our schemas, each as one line of text. Postgres leaves the list of rights
# empty while nobody has changed it; acldefault says what an empty list stands for.
DESCRIBE_EVERYTHING = """
  SELECT 'column ' || table_schema || '.' || table_name || '.' || column_name || ' ' || data_type || ' ' || is_nullable
    || ' ' || coalesce(column_default, '')
  FROM information_schema.columns WHERE table_schema = ANY (%(schemas)s)
  UNION ALL
  SELECT 'constraint ' || conrelid::regclass || ' ' || conname || ' ' || pg_get_constraintdef(oid)
  FROM pg_constraint WHERE connamespace::regnamespace::text = ANY (%(schemas)s)
  UNION ALL
  SELECT 'index ' || indexdef FROM pg_indexes WHERE schemaname = ANY (%(schemas)s)
  UNION ALL
  SELECT 'policy ' || policies::text FROM pg_policies AS policies WHERE schemaname = ANY (%(schemas)s)
  UNION ALL
  SELECT 'function ' || oid::regprocedure || ' ' || proowner::regrole || ' ' || coalesce(proacl::text, 'everyone')
    || ' ' || prosecdef || prosrc
  FROM pg_proc WHERE pronamespace::regnamespace::text = ANY (%(schemas)s)
  UNION ALL
  SELECT 'rights ' || oid::regclass || ' ' || relowner::regrole || ' ' || coalesce(relacl::text, '') || relrowsecurity
  FROM pg_class WHERE relnamespace::regnamespace::text = ANY (%(schemas)s) AND relkind IN ('r', 'p', 'v', 'S')
  UNION ALL
  SELECT 'schema ' || nspname || ' ' || coalesce(nspacl, acldefault('n', nspowner))::text
  FROM pg_namespace WHERE nspname = ANY (%(schemas)s)
  ORDER BY 1
"""
SCHEMAS = [*users.MAIN.schemas, *users.TELEMETRY.schemas, "public"]


def describe(database: Database) -> list[str]:
    with database.connect("postgres") as administrator:
        rows = administrator.execute(DESCRIBE_EVERYTHING, {"schemas": SCHEMAS}).fetchall()
    # Alembic's own table stays when all migrations are taken back.
    return [str(row[0]) for row in rows if "alembic_version" not in str(row[0])]


@pytest.mark.parametrize(
    ("name", "layout", "history"),
    [
        ("round_trip", users.MAIN, migrate.MAIN),
        ("round_trip_telemetry", users.TELEMETRY, migrate.TELEMETRY),
    ],
)
def test_forwards_backwards_and_forwards_again(server_port: int, name: str, layout: Layout, history: History) -> None:
    database = create_database(server_port, name, layout)
    empty = describe(database)

    migrate_forwards(database.migrator_address(), history)
    full = describe(database)
    migrate_back_to_nothing(database.migrator_address(), history)
    emptied = describe(database)
    migrate_forwards(database.migrator_address(), history)

    assert len(full) > len(empty)
    assert emptied == empty
    assert describe(database) == full


@pytest.mark.parametrize(
    ("name", "layout", "history"),
    [
        ("one_by_one", users.MAIN, migrate.MAIN),
        ("one_by_one_telemetry", users.TELEMETRY, migrate.TELEMETRY),
    ],
)
def test_each_migration_can_be_taken_back_alone(server_port: int, name: str, layout: Layout, history: History) -> None:
    """After a bad release only the newest one goes back. The round trip above would not see what it leaves behind."""
    database = create_database(server_port, name, layout)
    config = create_config(database.migrator_address(), history)
    states = [describe(database)]
    for _ in range(len(list(history.versions.glob("0*.py")))):
        command.upgrade(config, "+1")
        states.append(describe(database))

    while len(states) > 1:
        states.pop()
        command.downgrade(config, "-1")
        assert describe(database) == states[-1], f"migration {len(states)} leaves something behind"


def test_traces_from_before_are_in_the_summary_by_hour(server_port: int) -> None:
    telemetry = create_database(server_port, "older_traces", users.TELEMETRY)
    config = create_config(telemetry.migrator_address(), migrate.TELEMETRY)
    command.upgrade(config, "0001")
    team = str(uuid.uuid4())
    add_traces(telemetry, *[trace(team, total_ms=time) for time in [3, 30, 30]])
    command.upgrade(config, "0002")
    add_traces(telemetry, trace(team, total_ms=3))
    assert read(telemetry, team, "SELECT requests, latency_counts[1:5] FROM telemetry.traffic_hour") == [
        (4, [2, 0, 0, 2, 0])
    ]


def test_running_the_preparation_again_changes_nothing(database: Database) -> None:
    before = describe(database)

    with database.connect("postgres") as administrator:
        prepare_server(administrator, {})
    migrate_forwards(database.migrator_address())

    assert describe(database) == before
    # Without passwords in the environment, those that exist stay.
    database.connect("control_app").close()


def test_only_who_needs_the_traces_can_connect_to_them(telemetry: Database) -> None:
    for user in SERVICES:
        try:
            telemetry.connect(user).close()
            can_connect = True
        except psycopg.OperationalError:
            can_connect = False
        assert can_connect == (user in users.TELEMETRY.services), user


def test_users_have_no_special_powers(database: Database) -> None:
    with database.connect("postgres") as administrator:
        rows = administrator.execute(
            """SELECT rolname, rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication, rolcanlogin
               FROM pg_roles WHERE rolname = ANY (%s)""",
            [[MIGRATOR, FUNCTION_OWNER, *SERVICES]],
        ).fetchall()

    assert {name for name, _, _ in rows} == {MIGRATOR, FUNCTION_OWNER, *SERVICES}
    assert [name for name, has_powers, _ in rows if has_powers] == []
    assert [name for name, _, can_log_in in rows if not can_log_in] == [FUNCTION_OWNER]


def test_the_server_never_sees_a_password(database: Database) -> None:
    with database.connect("postgres") as administrator:
        rows = administrator.execute(
            "SELECT rolpassword FROM pg_authid WHERE rolname = ANY (%s)", [SERVICES]
        ).fetchall()

    assert len(rows) == len(SERVICES)
    assert all(str(row[0]).startswith("SCRAM-SHA-256$") for row in rows)


def test_strangers_cannot_connect(database: Database) -> None:
    with database.connect("postgres") as administrator:
        administrator.execute("CREATE ROLE stranger LOGIN PASSWORD 'only-for-tests'")

    try:
        database.connect("stranger").close()
    except psycopg.OperationalError as error:
        assert "permission denied for database" in str(error)
    else:
        raise AssertionError("a user without rights could connect")
