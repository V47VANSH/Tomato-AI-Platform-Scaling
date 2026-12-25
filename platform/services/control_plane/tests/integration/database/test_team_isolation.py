"""One team must never see or change what belongs to another, even when our own code forgets to filter."""

import uuid
from collections.abc import Callable

import psycopg
import pytest
from control_plane.database.users import FUNCTION_OWNER, SERVICES
from psycopg import sql
from psycopg.errors import CheckViolation, ForeignKeyViolation, InsufficientPrivilege

from .teams import Team, insert_key
from .throwaway_server import Database, set_identity

PLATFORM = uuid.UUID("00000000-0000-7000-8000-000000000001")

# The tables that belong to a team, with the column that names it.
TEAM_TABLES = {
    "teams": "id",
    "roles": "team_id",
    "role_permissions": "team_id",
    "team_members": "team_id",
    "api_keys": "team_id",
    "routes": "team_id",
    "route_targets": "team_id",
    "budgets": "team_id",
    "guardrail_policies": "team_id",
    "cache_policies": "team_id",
    "guardrail_groups": "team_id",
    "policies": "team_id",
    "tool_servers": "team_id",
}


def count(connection: psycopg.Connection, table: str) -> int:
    row = connection.execute(sql.SQL("SELECT count(*) FROM control.{}").format(sql.Identifier(table))).fetchone()
    assert row is not None
    return int(row[0])


def find_teams(connection: psycopg.Connection, table: str, column: str) -> set[uuid.UUID | None]:
    query = sql.SQL("SELECT DISTINCT {} FROM control.{}").format(sql.Identifier(column), sql.Identifier(table))
    return {row[0] for row in connection.execute(query)}


# Reading

# Other test files leave routes behind that their owner has shown to all teams or given to everyone.
OWNERS_OF_OPEN_ROUTES = """
SELECT DISTINCT team_id FROM control.things
WHERE kind = 'route' AND (
  is_listed OR EXISTS (SELECT FROM control.grants WHERE thing_id = things.id AND to_kind = 'everyone')
)
"""


def test_without_a_team_nothing_is_visible(database: Database, team_a: Team) -> None:
    with database.transaction("control_app") as app:
        for table in [*TEAM_TABLES, "users", "models", "model_prices"]:
            assert count(app, table) == 0, table


@pytest.mark.parametrize(("table", "column"), TEAM_TABLES.items())
def test_a_team_sees_only_its_own_rows_and_shared_ones(
    database: Database, team_a: Team, team_b: Team, table: str, column: str
) -> None:
    with database.transaction("control_platform") as platform:
        open_ones = platform.execute(OWNERS_OF_OPEN_ROUTES).fetchall() if table == "routes" else []
    with database.transaction("control_app", team_a.id) as app:
        assert find_teams(app, table, column) <= {team_a.id, None, *(owner for (owner,) in open_ones)}
        if table != "route_targets":  # the test team has no target
            assert team_a.id in find_teams(app, table, column)


def test_a_team_sees_only_its_own_people(database: Database, team_a: Team, team_b: Team) -> None:
    with database.transaction("control_app", team_a.id) as app:
        assert app.execute("SELECT id FROM control.users").fetchall() == [(team_a.person,)]


def test_the_team_is_forgotten_when_the_transaction_ends(database: Database, team_a: Team) -> None:
    """Connections are used again and again, so the next request must not inherit the team of the last one."""
    with database.connect("control_app") as connection:
        set_identity(connection, team_a.id)
        assert count(connection, "api_keys") == 1
        connection.commit()

        assert count(connection, "api_keys") == 0


def test_before_choosing_a_team_a_person_sees_only_their_own(database: Database, team_a: Team, team_b: Team) -> None:
    with database.transaction("control_app", person=team_a.person) as app:
        assert find_teams(app, "teams", "id") == {team_a.id}
        assert find_teams(app, "team_members", "user_id") == {team_a.person}
        assert count(app, "api_keys") == 0


def test_after_choosing_a_team_a_persons_other_teams_are_hidden(database: Database, team_a: Team, team_b: Team) -> None:
    with database.transaction("control_platform") as platform:
        platform.execute(
            "INSERT INTO control.team_members VALUES (%s, %s, %s)", [team_b.id, team_a.person, team_b.role]
        )

    with database.transaction("control_app", person=team_a.person) as app:
        assert find_teams(app, "teams", "id") == {team_a.id, team_b.id}
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        assert find_teams(app, "teams", "id") == {team_a.id}
        assert find_teams(app, "team_members", "team_id") == {team_a.id}


def test_nobody_sees_or_approves_tools_that_are_not_theirs(database: Database, team_a: Team, team_b: Team) -> None:
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        assert count(app, "tools") == 1
        changed = app.execute("UPDATE control.tools SET enabled = true RETURNING id").fetchall()
        assert len(changed) == 1  # only its own
    for change in ("tools SET approved_by = %s", "tool_servers SET approved_by = %s"):
        with (
            pytest.raises(InsufficientPrivilege),
            database.transaction("control_app", team_a.id, team_a.person) as app,
        ):
            app.execute(f"UPDATE control.{change}".encode(), [team_b.person])  # noqa: S608  both are written above


def test_a_team_cannot_read_how_a_provider_is_reached(database: Database, team_a: Team) -> None:
    with database.transaction("control_app", team_a.id) as app:
        app.execute("SELECT name FROM control.providers")
        with pytest.raises(InsufficientPrivilege):
            app.execute("SELECT credential_ciphertext FROM control.providers")


# Writing. Each function tries something that must be refused.


def key_for_another_team(app: psycopg.Connection, own: Team, other: Team) -> None:
    insert_key(app, other.id, role_id=other.role)


def key_with_another_teams_role(app: psycopg.Connection, own: Team, other: Team) -> None:
    insert_key(app, own.id, role_id=other.role)


def member_with_another_teams_role(app: psycopg.Connection, own: Team, other: Team) -> None:
    app.execute("UPDATE control.team_members SET role_id = %s", [other.role])


def another_teams_route_as_default(app: psycopg.Connection, own: Team, other: Team) -> None:
    app.execute("UPDATE control.teams SET default_route_id = %s", [other.route])


def shared_role(app: psycopg.Connection, own: Team, other: Team) -> None:
    app.execute("INSERT INTO control.roles (name) VALUES ('For everyone')")


def default_role(app: psycopg.Connection, own: Team, other: Team) -> None:
    app.execute("INSERT INTO control.roles (team_id, name, is_default) VALUES (%s, 'Fake', true)", [own.id])


def permission_for_another_teams_role(app: psycopg.Connection, own: Team, other: Team) -> None:
    app.execute("INSERT INTO control.role_permissions VALUES (%s, %s, 'keys.x')", [other.role, own.id])


def permission_for_a_shared_role(app: psycopg.Connection, own: Team, other: Team) -> None:
    app.execute(
        """INSERT INTO control.role_permissions (role_id, permission)
           SELECT id, 'evil.permission' FROM control.roles WHERE team_id IS NULL"""
    )


def switch_the_rules_off(app: psycopg.Connection, own: Team, other: Team) -> None:
    app.execute("ALTER TABLE control.api_keys DISABLE ROW LEVEL SECURITY")


def move_a_key(app: psycopg.Connection, own: Team, other: Team) -> None:
    app.execute("UPDATE control.api_keys SET team_id = %s", [other.id])


def new_team(app: psycopg.Connection, own: Team, other: Team) -> None:
    app.execute("INSERT INTO control.teams (slug, name) VALUES ('mine', 'Mine')")


@pytest.mark.parametrize(
    "attempt",
    [
        key_for_another_team,
        key_with_another_teams_role,
        member_with_another_teams_role,
        another_teams_route_as_default,
        shared_role,
        default_role,
        permission_for_another_teams_role,
        permission_for_a_shared_role,
        switch_the_rules_off,
        move_a_key,
        new_team,
    ],
)
def test_a_team_cannot(
    database: Database, team_a: Team, team_b: Team, attempt: Callable[[psycopg.Connection, Team, Team], None]
) -> None:
    with database.transaction("control_app", team_a.id) as app, pytest.raises(InsufficientPrivilege):
        attempt(app, team_a, team_b)


def test_a_team_cannot_give_a_key_the_platforms_role(database: Database, team_a: Team) -> None:
    """The team cannot see that role, so we name it the way an attacker who found out its id would."""
    with database.transaction("control_snapshot") as snapshot:
        row = snapshot.execute(
            "SELECT id FROM control.roles WHERE name = 'Admin' AND team_id = %s", [PLATFORM]
        ).fetchone()
    assert row is not None

    with database.transaction("control_app", team_a.id) as app, pytest.raises(InsufficientPrivilege):
        insert_key(app, team_a.id, role_id=row[0])


def test_a_team_cannot_change_rows_it_does_not_see(database: Database, team_a: Team, team_b: Team) -> None:
    """No error here: for this user the rows do not exist. That is also what lets us answer 404."""
    with database.transaction("control_app", team_a.id) as app:
        changed = app.execute("UPDATE control.api_keys SET revoked_at = now() WHERE team_id = %s", [team_b.id])
        assert changed.rowcount == 0
        deleted = app.execute("DELETE FROM control.roles WHERE is_default OR team_id = %s", [team_b.id])
        assert deleted.rowcount == 0


def test_a_child_cannot_point_to_another_teams_parent(database: Database, team_a: Team, team_b: Team) -> None:
    """Tried as administrator, whom no row rule stops: the foreign key covers the team as well."""
    with database.transaction("postgres") as administrator, pytest.raises(ForeignKeyViolation):
        administrator.execute(
            "INSERT INTO control.role_permissions VALUES (%s, %s, 'keys.x')", [team_b.role, team_a.id]
        )


@pytest.mark.parametrize("belongs_to_a_team", [True, False])
def test_platform_permissions_exist_only_in_the_platform_team(
    database: Database, team_a: Team, belongs_to_a_team: bool
) -> None:
    """Tried as administrator, whom no row rule stops: the table itself refuses."""
    with database.transaction("postgres") as administrator, pytest.raises(CheckViolation):
        administrator.execute(
            """INSERT INTO control.role_permissions
               SELECT id, team_id, 'platform.teams.manage' FROM control.roles
               WHERE team_id IS NOT DISTINCT FROM %s LIMIT 1""",
            [team_a.id if belongs_to_a_team else None],
        )


# The platform's own user


def test_the_platform_user_sees_all_teams(database: Database, team_a: Team, team_b: Team) -> None:
    with database.transaction("control_platform") as platform:
        assert {team_a.id, team_b.id, PLATFORM} <= find_teams(platform, "teams", "id")


def test_the_platform_user_does_not_change_a_teams_roles(database: Database, team_a: Team) -> None:
    with database.transaction("control_platform") as platform:
        assert platform.execute("DELETE FROM control.roles WHERE id = %s", [team_a.role]).rowcount == 0
        with pytest.raises(InsufficientPrivilege):
            platform.execute("INSERT INTO control.role_permissions VALUES (%s, %s, 'keys.x')", [team_a.role, team_a.id])


def test_the_platform_user_cannot_slip_a_shared_child_into_a_teams_role(database: Database, team_a: Team) -> None:
    """The foreign key does not check a row whose team is empty, so a row rule does."""
    with database.transaction("control_platform") as platform, pytest.raises(InsufficientPrivilege):
        platform.execute("INSERT INTO control.role_permissions VALUES (%s, NULL, 'usage.read')", [team_a.role])


def test_the_snapshot_user_reads_all_and_changes_nothing(database: Database, team_a: Team, team_b: Team) -> None:
    with database.transaction("control_snapshot") as snapshot:
        assert {team_a.id, team_b.id} <= find_teams(snapshot, "api_keys", "team_id")
        with pytest.raises(InsufficientPrivilege):
            snapshot.execute("UPDATE control.api_keys SET revoked_at = NULL")


# The whole database. These also fail for a table that a later migration adds without its rules.


def test_every_table_has_row_rules(database: Database) -> None:
    with database.connect("postgres") as administrator:
        unprotected = administrator.execute(
            """SELECT oid::regclass::text FROM pg_class
               WHERE relkind IN ('r', 'p') AND NOT relrowsecurity AND relname <> 'alembic_version'
                 AND relnamespace::regnamespace::text = ANY (%s)""",
            [["control", "audit", "billing", "cache", "knowledge", "agents", "demo"]],
        ).fetchall()
    assert unprotected == []


def test_no_service_can_get_round_the_rules(database: Database) -> None:
    """An owner is not bound by the rules of its tables, so no service may own one or act as one that does."""
    with database.connect("postgres") as administrator:
        owned = administrator.execute(
            "SELECT oid::regclass::text FROM pg_class WHERE relowner::regrole::text = ANY (%s)", [SERVICES]
        ).fetchall()
        acts_as_another = administrator.execute(
            """SELECT member::regrole::text, roleid::regrole::text FROM pg_auth_members
               WHERE member::regrole::text = ANY (%s)""",
            [SERVICES],
        ).fetchall()
    assert owned == []
    assert acts_as_another == []


def test_functions_are_not_open_to_everyone(database: Database) -> None:
    with database.connect("postgres") as administrator:
        functions = """
            SELECT oid::regprocedure::text FROM pg_proc
            WHERE pronamespace::regnamespace::text IN ('control', 'audit', 'billing', 'cache')
              AND has_function_privilege(%s, oid, 'EXECUTE') ORDER BY 1
        """
        of_everyone = administrator.execute(functions, ["public"]).fetchall()
        of_gateway = administrator.execute(functions, ["gateway"]).fetchall()
    assert of_everyone == []
    assert of_gateway == [("cache.forget_old(integer)",), ("control.current_team()",)]


@pytest.mark.parametrize("service", ["gateway", "ingester", "eval_runner", "agent_runtime"])
def test_other_services_cannot_read_the_control_tables(database: Database, service: str) -> None:
    with database.transaction(service) as connection, pytest.raises(InsufficientPrivilege):
        connection.execute("SELECT * FROM control.api_keys")


@pytest.mark.parametrize("service", SERVICES)
def test_no_service_can_become_another_user(database: Database, service: str) -> None:
    for user in ["postgres", "migrator", FUNCTION_OWNER]:
        with database.transaction(service) as connection, pytest.raises(InsufficientPrivilege):
            connection.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(user)))
