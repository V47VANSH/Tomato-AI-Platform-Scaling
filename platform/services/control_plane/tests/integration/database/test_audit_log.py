"""The audit log can only grow, records who really wrote, and shows every later change."""

import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from control_plane.database.users import SERVICES
from psycopg.errors import CheckViolation, InsufficientPrivilege

from .teams import Team
from .throwaway_server import Database


def append(connection: psycopg.Connection, team: uuid.UUID | None, action: str = "key.created") -> int:
    row = connection.execute(
        """SELECT audit.append(
             p_action => %s, p_team => %s, p_actor_kind => 'person', p_actor_id => 'asha', p_entity => 'api_keys',
             p_entity_id => 'key-1', p_on_behalf_of => 'support', p_request_id => gen_random_uuid(),
             p_before => '{"name": "old"}', p_after => '{"name": "new"}', p_source_ip => '10.0.0.7')""",
        [action, team],
    ).fetchone()
    assert row is not None
    return int(row[0])


def find_broken_entry(connection: psycopg.Connection, team: uuid.UUID | None) -> int | None:
    row = connection.execute("SELECT audit.first_broken_entry(%s)", [team]).fetchone()
    assert row is not None
    return None if row[0] is None else int(row[0])


# Writing


def test_an_entry_records_who_really_wrote(database: Database, team_a: Team) -> None:
    with database.transaction("control_app", team_a.id) as app:
        append(app, team_a.id)
        row = app.execute(
            """SELECT written_by, action, outcome, clock_timestamp() - created_at < interval '1 minute'
               FROM audit.audit_log"""
        ).fetchone()
    assert row == ("control_app", "key.created", "done", True)


def test_an_entry_disappears_with_the_change_it_describes(database: Database, team_a: Team) -> None:
    with database.connect("control_app") as app:
        app.execute("SELECT set_config('app.team', %s, true)", [str(team_a.id)])
        append(app, team_a.id)
        app.rollback()
    with database.transaction("control_platform") as platform:
        assert platform.execute("SELECT FROM audit.audit_log WHERE team_id = %s", [team_a.id]).rowcount == 0


@pytest.mark.parametrize(
    ("service", "action"),
    [
        ("control_app", "refund.approved"),
        ("control_app", "provider.created"),
        ("agent_runtime", "key.created"),
        ("agent_runtime", "role.changed"),
        ("agent_runtime", "budget.raised"),
        ("control_platform", "refund.approved"),
    ],
)
def test_a_service_records_only_its_own_kinds_of_action(
    database: Database, team_a: Team, service: str, action: str
) -> None:
    with database.transaction(service, team_a.id) as connection, pytest.raises(InsufficientPrivilege):
        append(connection, team_a.id, action)


@pytest.mark.parametrize(("service", "action"), [("control_app", "key.created"), ("agent_runtime", "refund.approved")])
def test_a_service_records_only_for_the_current_team(
    database: Database, team_a: Team, team_b: Team, service: str, action: str
) -> None:
    # The team that is set, and the team that is named.
    for current, named in [(team_a.id, team_b.id), (team_a.id, None), (None, team_a.id), (None, None)]:
        with database.transaction(service, current) as connection, pytest.raises(InsufficientPrivilege):
            append(connection, named, action)


def test_only_the_platform_records_actions_of_no_team(database: Database) -> None:
    with database.transaction("control_platform") as platform:
        append(platform, None, "provider.created")
        append(platform, None, "price.added")
        assert find_broken_entry(platform, None) is None


def test_an_action_needs_a_kind_and_a_verb(database: Database, team_a: Team) -> None:
    with database.transaction("control_app", team_a.id) as app, pytest.raises(CheckViolation):
        append(app, team_a.id, "key")


@pytest.mark.parametrize("service", SERVICES)
@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO audit.audit_log (action) VALUES ('key.created')",
        "UPDATE audit.audit_log SET actor_id = 'someone else'",
        "DELETE FROM audit.audit_log",
        "TRUNCATE audit.audit_log",
        "ALTER TABLE audit.audit_log DISABLE ROW LEVEL SECURITY",
        "INSERT INTO audit.allowed_actions VALUES ('gateway', 'key')",
        "DROP FUNCTION audit.first_broken_entry(uuid)",
    ],
)
def test_no_service_can_touch_the_table(database: Database, service: str, statement: str) -> None:
    with database.transaction(service) as connection, pytest.raises(InsufficientPrivilege):
        connection.execute(statement.encode())


def test_a_caller_cannot_slip_in_its_own_function(database: Database, team_a: Team) -> None:
    """audit.append runs with its owner's rights, so it must not run code of the caller."""
    with database.transaction("control_app", team_a.id) as app, pytest.raises(InsufficientPrivilege):
        app.execute("CREATE FUNCTION pg_temp.sha256(bytea) RETURNS bytea LANGUAGE sql AS 'SELECT NULL::bytea'")


# Reading


def test_a_team_reads_only_its_own_entries(database: Database, team_a: Team, team_b: Team) -> None:
    for team in (team_a, team_b):
        with database.transaction("control_app", team.id) as app:
            append(app, team.id)

    with database.transaction("control_app", team_a.id) as app:
        assert app.execute("SELECT DISTINCT team_id FROM audit.audit_log").fetchall() == [(team_a.id,)]
    with database.transaction("agent_runtime", team_a.id) as runtime, pytest.raises(InsufficientPrivilege):
        runtime.execute("SELECT * FROM audit.audit_log")


# The chain


@pytest.fixture
def chain(database: Database, team_a: Team) -> list[int]:
    """Five entries of one team, each saved on its own."""
    entries = []
    for _ in range(5):
        with database.transaction("control_app", team_a.id) as app:
            entries.append(append(app, team_a.id))
    return entries


def test_writers_at_the_same_time_keep_one_chain(database: Database, team_a: Team) -> None:
    def write(_: int) -> None:
        with database.transaction("control_app", team_a.id) as app:
            append(app, team_a.id)

    with ThreadPoolExecutor(max_workers=12) as writers:
        list(writers.map(write, range(60)))

    with database.transaction("control_app", team_a.id) as app:
        assert app.execute("SELECT count(*), count(DISTINCT row_hash) FROM audit.audit_log").fetchone() == (60, 60)
        assert find_broken_entry(app, team_a.id) is None


def test_the_chain_is_whole_in_every_time_zone(database: Database, team_a: Team, chain: list[int]) -> None:
    with database.transaction("control_app", team_a.id) as app:
        for zone in ["UTC", "Asia/Kolkata", "America/New_York"]:
            app.execute("SELECT set_config('TimeZone', %s, true)", [zone])
            app.execute("SELECT set_config('DateStyle', 'German', true)")
            assert find_broken_entry(app, team_a.id) is None, zone


# Every column, with a value that a person who hides something could write into it.
FORGED_VALUES = {
    "written_by": "'control_platform'",
    "actor_kind": "'service'",
    "actor_id": "'someone else'",
    "on_behalf_of": "NULL",
    "request_id": "gen_random_uuid()",
    "action": "'key.viewed'",
    "entity": "'roles'",
    "entity_id": "'key-2'",
    "before": "NULL",
    "after": """'{"name": "other"}'""",
    "outcome": "'refused'",
    "source_ip": "'10.0.0.8'",
    "created_at": "created_at - interval '1 microsecond'",
    "previous_hash": "'0'",
    "row_hash": "'0'",
}


@pytest.fixture
def tamper(database: Database) -> Iterator[Callable[[str, list[object]], None]]:
    """Change the table as the administrator, the only one who can. The chain is there to show it."""
    with database.connect("postgres") as administrator:

        def run(statement: str, values: list[object]) -> None:
            assert administrator.execute(statement.encode(), values).rowcount > 0
            administrator.commit()

        yield run


def test_the_forged_values_cover_every_column(database: Database) -> None:
    with database.connect("postgres") as administrator:
        rows = administrator.execute(
            """SELECT column_name FROM information_schema.columns
               WHERE table_schema = 'audit' AND table_name = 'audit_log'"""
        ).fetchall()
    # The order comes from the id, and an entry that changes its team leaves its chain. Both have a test below.
    assert {row[0] for row in rows} == {*FORGED_VALUES, "id", "team_id"}


@pytest.mark.parametrize("column", FORGED_VALUES)
def test_an_edited_entry_is_found(
    database: Database, team_a: Team, chain: list[int], tamper: Callable[[str, list[object]], None], column: str
) -> None:
    tamper(f"UPDATE audit.audit_log SET {column} = {FORGED_VALUES[column]} WHERE id = %s", [chain[2]])  # noqa: S608
    with database.transaction("control_app", team_a.id) as app:
        assert find_broken_entry(app, team_a.id) == chain[2]


def test_an_edited_entry_with_a_new_hash_is_found_at_the_next(
    database: Database, team_a: Team, chain: list[int], tamper: Callable[[str, list[object]], None]
) -> None:
    tamper("UPDATE audit.audit_log SET actor_id = 'someone else' WHERE id = %s", [chain[2]])
    tamper("UPDATE audit.audit_log AS log SET row_hash = audit.hash_entry(log) WHERE id = %s", [chain[2]])
    with database.transaction("control_app", team_a.id) as app:
        assert find_broken_entry(app, team_a.id) == chain[3]


@pytest.mark.parametrize("position", [0, 2])
def test_a_removed_entry_is_found_at_the_next(
    database: Database, team_a: Team, chain: list[int], tamper: Callable[[str, list[object]], None], position: int
) -> None:
    tamper("DELETE FROM audit.audit_log WHERE id = %s", [chain[position]])
    with database.transaction("control_app", team_a.id) as app:
        assert find_broken_entry(app, team_a.id) == chain[position + 1]


def test_an_entry_moved_to_another_team_is_found_in_both(
    database: Database, team_a: Team, team_b: Team, chain: list[int], tamper: Callable[[str, list[object]], None]
) -> None:
    tamper("UPDATE audit.audit_log SET team_id = %s WHERE id = %s", [team_b.id, chain[2]])
    with database.transaction("control_platform") as platform:
        assert find_broken_entry(platform, team_a.id) == chain[3]
        assert find_broken_entry(platform, team_b.id) == chain[2]


def test_entries_in_another_order_are_found(
    database: Database, team_a: Team, chain: list[int], tamper: Callable[[str, list[object]], None]
) -> None:
    tamper("UPDATE audit.audit_log SET id = DEFAULT WHERE id = %s", [chain[1]])  # DEFAULT: the next number
    with database.transaction("control_app", team_a.id) as app:
        assert find_broken_entry(app, team_a.id) == chain[2]
