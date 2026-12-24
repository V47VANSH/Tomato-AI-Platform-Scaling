"""The rules about rights that the database keeps, whatever our code does: admins, default roles and keys."""

import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from control_plane.database.migrate import migrate_forwards
from control_plane.domain.permissions import Permission
from psycopg.errors import InsufficientPrivilege

from .teams import Team, insert, insert_key
from .throwaway_server import Database, create_database, set_identity

PLATFORM = uuid.UUID("00000000-0000-7000-8000-000000000001")
LAST_ADMIN = "TM001"  # our own code for this refusal, so the driver has no class for it


@contextmanager
def refused_because_of_the_last_admin() -> Iterator[None]:
    with pytest.raises(psycopg.DatabaseError) as refusal:
        yield
    assert refusal.value.sqlstate == LAST_ADMIN


def find_role(database: Database, name: str, team: uuid.UUID | None = None) -> uuid.UUID:
    """A default role. Without a team, one of the four that all teams share."""
    with database.transaction("control_snapshot") as snapshot:
        row = snapshot.execute(
            "SELECT id FROM control.roles WHERE is_default AND name = %s AND team_id IS NOT DISTINCT FROM %s",
            [name, team],
        ).fetchone()
    assert row is not None
    assert isinstance(row[0], uuid.UUID)
    return row[0]


def add_person(database: Database, team: uuid.UUID, role: uuid.UUID) -> uuid.UUID:
    person = uuid.uuid4()
    with database.transaction("control_platform") as platform:
        platform.execute("INSERT INTO control.users VALUES (%s, %s, 'Ravi')", [person, f"{person}@example.com"])
        platform.execute("INSERT INTO control.team_members VALUES (%s, %s, %s)", [team, person, role])
    return person


def disable(database: Database, *people: uuid.UUID) -> None:
    with database.transaction("control_platform") as platform:
        platform.execute("UPDATE control.users SET disabled_at = now() WHERE id = ANY (%s)", [list(people)])


@pytest.fixture
def admin(database: Database, team_a: Team) -> uuid.UUID:
    """The only admin of team A. Its other member has a role of the team's own."""
    return add_person(database, team_a.id, find_role(database, "Admin"))


def test_code_and_database_know_the_same_permissions(database: Database) -> None:
    with database.transaction("control_snapshot") as snapshot:
        rows = snapshot.execute(
            """SELECT DISTINCT permission FROM control.role_permissions
               JOIN control.roles ON roles.id = role_id WHERE is_default"""
        ).fetchall()
    assert {row[0] for row in rows} == set(Permission)


# The last admin. Each function takes the right away in another way.


def leave(app: psycopg.Connection, team: Team, person: uuid.UUID) -> None:
    app.execute("DELETE FROM control.team_members WHERE user_id = %s", [person])


def become_something_else(app: psycopg.Connection, team: Team, person: uuid.UUID) -> None:
    app.execute("UPDATE control.team_members SET role_id = %s WHERE user_id = %s", [team.role, person])


def become_a_shared_viewer(app: psycopg.Connection, team: Team, person: uuid.UUID) -> None:
    app.execute(
        """UPDATE control.team_members
           SET role_id = (SELECT id FROM control.roles WHERE team_id IS NULL AND name = 'Viewer')
           WHERE user_id = %s""",
        [person],
    )


def everybody_leaves(app: psycopg.Connection, team: Team, person: uuid.UUID) -> None:
    app.execute("DELETE FROM control.team_members")


@pytest.mark.parametrize("way", [leave, become_something_else, become_a_shared_viewer, everybody_leaves])
def test_the_last_admin_stays(
    database: Database, team_a: Team, admin: uuid.UUID, way: Callable[[psycopg.Connection, Team, uuid.UUID], None]
) -> None:
    with refused_because_of_the_last_admin(), database.transaction("control_app", team_a.id) as app:
        way(app, team_a, admin)

    second = add_person(database, team_a.id, find_role(database, "Admin"))
    with database.transaction("control_app", team_a.id) as app:
        leave(app, team_a, admin)
        assert app.execute("SELECT count(*) FROM control.team_members WHERE user_id = %s", [second]).fetchone() == (1,)


def test_the_platforms_own_user_cannot_remove_the_last_admin_either(database: Database, admin: uuid.UUID) -> None:
    with refused_because_of_the_last_admin(), database.transaction("control_platform") as platform:
        platform.execute("DELETE FROM control.team_members WHERE user_id = %s", [admin])


def test_everybody_else_can_leave(database: Database, team_a: Team, admin: uuid.UUID) -> None:
    with database.transaction("control_app", team_a.id) as app:
        leave(app, team_a, team_a.person)


def test_a_team_that_never_had_an_admin_is_left_alone(database: Database, team_a: Team) -> None:
    """Teams made by an operator or by the test hook have none."""
    with database.transaction("control_app", team_a.id) as app:
        leave(app, team_a, team_a.person)


def test_an_admin_role_of_their_own_does_not_count(database: Database, team_a: Team, admin: uuid.UUID) -> None:
    """A team may call one of its roles Admin. It can have any rights, or none."""
    with database.transaction("control_app", team_a.id) as app:
        false_admin = insert(
            app, "INSERT INTO control.roles (team_id, name) VALUES (%s, 'Admin') RETURNING id", team_a.id
        )
    add_person(database, team_a.id, false_admin)
    with refused_because_of_the_last_admin(), database.transaction("control_app", team_a.id) as app:
        leave(app, team_a, admin)


def test_an_account_that_was_disabled_is_no_admin(database: Database, team_a: Team, admin: uuid.UUID) -> None:
    second = add_person(database, team_a.id, find_role(database, "Admin"))
    disable(database, second)

    with refused_because_of_the_last_admin(), database.transaction("control_app", team_a.id) as app:
        leave(app, team_a, admin)
    with refused_because_of_the_last_admin():
        disable(database, admin)
    # The one who is disabled already can be removed.
    with database.transaction("control_app", team_a.id) as app:
        leave(app, team_a, second)


def test_two_admins_cannot_be_disabled_together(database: Database, team_a: Team, admin: uuid.UUID) -> None:
    second = add_person(database, team_a.id, find_role(database, "Admin"))
    with refused_because_of_the_last_admin():
        disable(database, admin, second)


def test_a_disabled_person_can_come_back(database: Database, team_a: Team) -> None:
    disable(database, team_a.person)
    with database.transaction("control_platform") as platform:
        platform.execute("UPDATE control.users SET disabled_at = NULL WHERE id = %s", [team_a.person])


def test_a_disabled_team_needs_no_admin(database: Database, team_a: Team, admin: uuid.UUID) -> None:
    with database.transaction("control_platform") as platform:
        platform.execute("UPDATE control.teams SET status = 'disabled' WHERE id = %s", [team_a.id])
    disable(database, admin)


def test_only_its_own_admin_role_counts_in_the_platform_team(server_port: int) -> None:
    """The shared one has no right over the platform. In a database of its own: all tests share the Platform team."""
    database = create_database(server_port, "platform_admins")
    migrate_forwards(database.migrator_address())
    real = add_person(database, PLATFORM, find_role(database, "Admin", PLATFORM))
    add_person(database, PLATFORM, find_role(database, "Admin"))
    with refused_because_of_the_last_admin():
        disable(database, real)


def test_two_admins_who_remove_each_other(database: Database, team_a: Team, admin: uuid.UUID) -> None:
    """The first one succeeds. The second one has to wait for it, and then finds that nobody else is left."""
    second = add_person(database, team_a.id, find_role(database, "Admin"))
    refusals: list[str | None] = []

    def remove_the_first() -> None:
        try:
            with database.transaction("control_app", team_a.id) as other:
                leave(other, team_a, admin)
        except psycopg.DatabaseError as refusal:
            refusals.append(refusal.sqlstate)

    with database.transaction("control_app", team_a.id) as one:
        leave(one, team_a, second)
        at_the_same_moment = threading.Thread(target=remove_the_first)
        at_the_same_moment.start()
        wait_until_somebody_waits(database)

    at_the_same_moment.join(timeout=30)
    assert refusals == [LAST_ADMIN]
    with database.transaction("control_snapshot") as snapshot:
        left = snapshot.execute(
            "SELECT user_id FROM control.team_members WHERE team_id = %s AND user_id = ANY (%s)",
            [team_a.id, [admin, second]],
        ).fetchall()
    assert left == [(admin,)]


def wait_until_somebody_waits(database: Database) -> None:
    """Until the second transaction stands in front of the lock that the first one holds."""
    with database.connect("postgres") as administrator:
        administrator.autocommit = True
        for _ in range(1000):
            row = administrator.execute(
                """SELECT count(*), pg_sleep(0.01) FROM pg_locks
                   WHERE locktype = 'advisory' AND NOT granted
                     AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"""
            ).fetchone()
            assert row is not None
            if row[0] > 0:
                return
    pytest.fail("the second one did not wait")


# Default roles


def test_nobody_changes_the_default_roles(database: Database) -> None:
    viewer = find_role(database, "Viewer")
    platform_admin = find_role(database, "Admin", PLATFORM)
    with database.transaction("control_platform") as platform:
        for statement in (
            "UPDATE control.roles SET name = 'Weak' WHERE id = ANY (%s)",
            "DELETE FROM control.role_permissions WHERE role_id = ANY (%s)",
            "DELETE FROM control.roles WHERE id = ANY (%s)",
        ):
            assert platform.execute(statement.encode(), [[viewer, platform_admin]]).rowcount == 0, statement


@pytest.mark.parametrize(
    ("statement", "values"),
    [
        ("INSERT INTO control.roles (name, is_default) VALUES ('Fifth', true)", []),
        ("INSERT INTO control.roles (team_id, name, is_default) VALUES (%s, 'Fifth', true)", [PLATFORM]),
        (
            """INSERT INTO control.role_permissions (role_id, permission)
               SELECT id, 'members.manage' FROM control.roles WHERE team_id IS NULL AND name = 'Viewer'""",
            [],
        ),
        (
            """INSERT INTO control.role_permissions SELECT id, team_id, 'platform.people.manage'
               FROM control.roles WHERE team_id = %s AND name = 'Viewer'""",
            [PLATFORM],
        ),
    ],
)
def test_nobody_adds_to_the_default_roles(database: Database, statement: str, values: list[object]) -> None:
    with database.transaction("control_platform") as platform, pytest.raises(InsufficientPrivilege):
        platform.execute(statement.encode(), values)


@pytest.mark.parametrize("team", [None, PLATFORM])
def test_the_platform_makes_custom_roles_for_all_teams_and_for_itself(
    database: Database, team: uuid.UUID | None
) -> None:
    with database.transaction("control_platform") as platform:
        role = insert(platform, "INSERT INTO control.roles (team_id, name) VALUES (%s, 'Auditor') RETURNING id", team)
        platform.execute("INSERT INTO control.role_permissions VALUES (%s, %s, 'usage.read')", [role, team])
        assert platform.execute("DELETE FROM control.roles WHERE id = %s", [role]).rowcount == 1


# Keys


@pytest.mark.parametrize("user", ["control_app", "control_platform"])
def test_a_revoked_key_never_works_again(database: Database, team_a: Team, user: str) -> None:
    with database.transaction(user, team_a.id) as connection:
        assert connection.execute("UPDATE control.api_keys SET revoked_at = now()").rowcount >= 1
    with database.transaction(user, team_a.id) as connection:
        for change in ("revoked_at = NULL", "revoked_at = now() + interval '1 year'", "name = 'another'"):
            assert connection.execute(f"UPDATE control.api_keys SET {change}".encode()).rowcount == 0  # noqa: S608


@pytest.mark.parametrize("user", ["control_app", "control_platform"])
def test_nobody_makes_a_key_in_the_name_of_somebody_else(database: Database, team_a: Team, user: str) -> None:
    def make_key(connection: psycopg.Connection, owner: uuid.UUID) -> None:
        in_a_week = datetime.now(UTC) + timedelta(days=7)
        insert_key(connection, team_a.id, owner_kind="person", owner_user_id=owner, expires_at=in_a_week)

    another = add_person(database, team_a.id, team_a.role)
    with database.transaction(user, team_a.id, team_a.person) as connection:
        make_key(connection, team_a.person)
    with database.transaction(user, team_a.id, team_a.person) as connection, pytest.raises(InsufficientPrivilege):
        make_key(connection, another)
    with database.transaction(user, team_a.id) as connection, pytest.raises(InsufficientPrivilege):
        make_key(connection, team_a.person)  # nobody is signed in


# Finding a person of another team by the address


def test_a_team_finds_a_person_by_the_address_and_learns_only_the_id(
    database: Database, team_a: Team, team_b: Team
) -> None:
    with database.transaction("control_platform") as platform:
        row = platform.execute("SELECT email FROM control.users WHERE id = %s", [team_b.person]).fetchone()
    assert row is not None
    address = str(row[0])

    with database.connect("control_app") as app:
        set_identity(app, team_a.id)
        for spelling in (address, address.upper()):
            assert app.execute("SELECT control.find_person(%s)", [spelling]).fetchone() == (team_b.person,)
        assert app.execute("SELECT control.find_person('nobody@example.com')").fetchone() == (None,)
        assert app.execute("SELECT count(*) FROM control.users WHERE id = %s", [team_b.person]).fetchone() == (0,)

    disable(database, team_b.person)
    with database.transaction("control_app", team_a.id) as app:
        assert app.execute("SELECT control.find_person(%s)", [address]).fetchone() == (None,)


# A cap


def test_a_team_removes_its_budget_but_never_its_cap(database: Database, team_a: Team) -> None:
    """Without the row, there would be no cap either."""

    def remove() -> int:
        with database.transaction("control_app", team_a.id) as app:
            return app.execute("DELETE FROM control.budgets WHERE period = 'month'").rowcount

    with database.transaction("control_platform") as platform:
        platform.execute("UPDATE control.budgets SET ceiling_micro_inr = 5000000 WHERE team_id = %s", [team_a.id])
    assert remove() == 0
    with database.transaction("control_platform") as platform:
        platform.execute("UPDATE control.budgets SET ceiling_micro_inr = NULL WHERE team_id = %s", [team_a.id])
    assert remove() == 1
