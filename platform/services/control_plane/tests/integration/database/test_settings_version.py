"""Every change to a setting must be noticed. A gateway that misses one would go on accepting a revoked key."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege

from .teams import Team, insert_key
from .throwaway_server import Database


def read_version(database: Database) -> uuid.UUID:
    with database.transaction("control_snapshot") as snapshot:
        row = snapshot.execute("SELECT version FROM control.settings_version").fetchone()
    assert row is not None
    assert isinstance(row[0], uuid.UUID)
    return row[0]


def test_every_table_of_settings_is_watched(database: Database) -> None:
    """Also fails for a table that a later migration adds and forgets to watch."""
    with database.connect("postgres") as administrator:
        forgotten = administrator.execute(
            """SELECT relname FROM pg_class
               WHERE relkind = 'r' AND relnamespace = 'control'::regnamespace
                 AND relname NOT IN ('settings_version', 'alembic_version')
                 AND relname <> 'change_requests' -- a wish is no setting. What it changes is in another table
                 AND relname <> 'ended_sessions' -- about people in the console, and no gateway knows them
                 AND relname <> 'key_rules' -- they are asked when somebody makes a key
                 AND relname NOT IN ('false_alarms', 'opinions') -- what people think about a request that is over
                 -- what has happened, and whom to tell
                 AND relname NOT IN ('alerts', 'alert_channels', 'alert_deliveries')
                 -- the gateway asks for one of these when a person calls a tool
                 AND relname NOT IN ('tool_sign_ins', 'tool_sign_ins_begun', 'tool_calls')
                 -- only for the agent runtime. The gateways know the agents themselves
                 AND relname NOT IN ('agent_versions', 'agent_schedules', 'skills')
                 AND relname <> 'refund_rules' -- the agent runtime asks for them at each refund
                 -- only for the eval runner, whose requests come to the gateways like all others
                 AND relname NOT IN ('datasets', 'dataset_items', 'eval_runs', 'eval_variants', 'eval_results')
                 AND NOT EXISTS (SELECT FROM pg_trigger WHERE tgrelid = pg_class.oid AND tgname = 'settings_change')"""
        ).fetchall()
    assert forgotten == []


def test_adding_changing_and_deleting_each_give_a_new_version(database: Database, team_a: Team) -> None:
    versions = [read_version(database)]
    for statement in (
        "INSERT INTO control.role_permissions VALUES (%(role)s, %(team)s, 'cache.edit')",
        "UPDATE control.api_keys SET revoked_at = now() WHERE id = %(key)s",
        "DELETE FROM control.role_permissions WHERE role_id = %(role)s AND permission = 'cache.edit'",
    ):
        with database.transaction("control_app", team_a.id) as app:
            app.execute(statement, {"role": team_a.role, "team": team_a.id, "key": team_a.key})
        versions.append(read_version(database))
    assert len(set(versions)) == 4


def test_reading_and_a_change_that_fails_leave_the_version_alone(database: Database, team_a: Team) -> None:
    before = read_version(database)
    with database.transaction("control_app", team_a.id) as app:
        app.execute("SELECT * FROM control.api_keys")
    with pytest.raises(ZeroDivisionError), database.transaction("control_app", team_a.id) as app:
        insert_key(app, team_a.id, role_id=team_a.role)
        raise ZeroDivisionError
    assert read_version(database) == before


def test_many_changes_in_one_transaction_make_one_version(database: Database, team_a: Team) -> None:
    """The new version appears together with the change, and not while the transaction is still open."""
    before = read_version(database)
    with database.transaction("control_app", team_a.id) as app:
        for _ in range(20):
            insert_key(app, team_a.id, role_id=team_a.role)
        assert read_version(database) == before
    assert read_version(database) != before


def test_changes_at_the_same_time_are_all_counted(database: Database, team_a: Team) -> None:
    def add_key(_: int) -> uuid.UUID:
        with database.transaction("control_app", team_a.id) as app:
            insert_key(app, team_a.id, role_id=team_a.role)
        return read_version(database)

    before = read_version(database)
    with ThreadPoolExecutor(8) as pool:
        assert before not in set(pool.map(add_key, range(24)))


def test_nobody_can_write_the_version(database: Database, team_a: Team) -> None:
    for service in ("control_app", "control_platform", "control_snapshot"):
        with database.transaction(service, team_a.id) as connection, pytest.raises(InsufficientPrivilege):
            connection.execute("UPDATE control.settings_version SET version = gen_random_uuid()")


def test_a_team_cannot_raise_its_own_cap(database: Database, team_a: Team) -> None:
    with database.transaction("control_app", team_a.id) as app, pytest.raises(InsufficientPrivilege):
        app.execute("UPDATE control.budgets SET ceiling_micro_inr = 999")


@pytest.mark.parametrize(("limit", "is_allowed"), [(1000, True), (1001, False), (None, False)])
def test_a_budget_stays_within_the_cap(database: Database, team_a: Team, limit: int | None, is_allowed: bool) -> None:
    with database.transaction("control_platform") as platform:
        platform.execute(
            "UPDATE control.budgets SET limit_micro_inr = 1, ceiling_micro_inr = 1000 WHERE team_id = %s", [team_a.id]
        )
    with database.connect("control_app") as app:
        app.execute("SELECT set_config('app.team', %s, true)", [str(team_a.id)])
        change = "UPDATE control.budgets SET limit_micro_inr = %s, limit_tokens = 5"
        if is_allowed:
            assert app.execute(change, [limit]).rowcount == 1
        else:
            with pytest.raises(psycopg.errors.CheckViolation, match="within_the_cap"):
                app.execute(change, [limit])
