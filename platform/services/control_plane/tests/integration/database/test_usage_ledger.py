"""The ledger: every record counts exactly once, and nobody can change what is written."""

import json
import uuid
from datetime import UTC, date, datetime, timedelta

import psycopg
import pytest
from psycopg.errors import CheckViolation, DataError, InsufficientPrivilege, NotNullViolation

from .throwaway_server import Database

# A moment in the middle of an hour of India, today, so that its month is always there.
NOW = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
MODEL = str(uuid.uuid4())


def record(team: str, **changes: object) -> dict[str, object]:
    """A usage record, as a gateway sends it."""
    return {
        "v": 1,
        "request_id": str(uuid.uuid4()),
        "team_id": team,
        "api_key_id": None,
        "model_id": MODEL,
        "price_id": str(uuid.uuid4()),
        "input_tokens": 10,
        "output_tokens": 5,
        "cost_micro_inr": 700,
        "is_estimated": False,
        "occurred_at": NOW.isoformat(),
        **changes,
    }


def add(database: Database, *records: dict[str, object]) -> int:
    with database.transaction("ingester") as ingester:
        row = ingester.execute("SELECT billing.add_usage(%s)", [json.dumps(records)]).fetchone()
        assert row is not None
        return int(row[0])


def read_hours(database: Database, team: str) -> list[tuple[object, ...]]:
    with database.transaction("control_platform") as platform:
        return platform.execute(
            """SELECT hour, requests, input_tokens, output_tokens, cost_micro_inr
               FROM billing.usage_hour WHERE team_id = %s ORDER BY hour, model_id""",
            [team],
        ).fetchall()


def count_rows(database: Database, team: str) -> int:
    with database.transaction("control_platform") as platform:
        row = platform.execute("SELECT count(*) FROM billing.usage_ledger WHERE team_id = %s", [team]).fetchone()
        assert row is not None
        return int(row[0])


@pytest.fixture
def team() -> str:
    return str(uuid.uuid4())


def test_a_record_counts_once_however_often_it_comes(database: Database, team: str) -> None:
    one, other = record(team), record(team, cost_micro_inr=300, api_key_id=str(uuid.uuid4()), is_estimated=True)

    assert add(database, one, one) == 1  # twice in one delivery
    assert add(database, one, other) == 1  # and again in the next one
    assert add(database, one, other) == 0
    assert add(database) == 0

    assert count_rows(database, team) == 2
    assert [row[1:] for row in read_hours(database, team)] == [(2, 20, 10, 1000)]


def test_every_field_arrives(database: Database, team: str) -> None:
    sent = record(team, api_key_id=str(uuid.uuid4()), is_estimated=True)
    add(database, sent)

    with database.transaction("control_platform") as platform:
        row = platform.execute(
            "SELECT to_jsonb(usage_ledger) FROM billing.usage_ledger WHERE team_id = %s", [team]
        ).fetchone()
    assert row is not None
    saved = row[0]
    assert datetime.fromisoformat(saved.pop("occurred_at")) == NOW
    assert (saved.pop("cache_read_tokens"), saved.pop("cache_write_tokens")) == (0, 0)  # most records do not name them
    assert saved | {"v": 1, "occurred_at": sent["occurred_at"]} == sent


def test_tokens_from_the_cache_of_a_provider_are_kept(database: Database, team: str) -> None:
    add(database, record(team, cache_read_tokens=6, cache_write_tokens=4))
    with database.transaction("control_platform") as platform:
        statement = "SELECT cache_read_tokens, cache_write_tokens FROM billing.usage_ledger WHERE team_id = %s"
        assert platform.execute(statement, [team]).fetchall() == [(6, 4)]

    with pytest.raises(CheckViolation):  # they are a part of the 10 input tokens
        add(database, record(team, cache_read_tokens=7, cache_write_tokens=4))


def test_hours_and_months_are_those_of_india(database: Database, team: str) -> None:
    # Midnight in India is 18:30 in UTC. One record a second before the new month, one at its first moment.
    first_moment = datetime(2031, 3, 31, 18, 30, tzinfo=UTC)
    before = first_moment - timedelta(seconds=1)
    add(database, record(team, occurred_at=before.isoformat()), record(team, occurred_at=first_moment.isoformat()))

    assert [row[0] for row in read_hours(database, team)] == [first_moment - timedelta(hours=1), first_moment]
    with database.connect("postgres") as administrator:
        parts = administrator.execute(
            """SELECT tableoid::regclass::text FROM billing.usage_ledger WHERE team_id = %s ORDER BY occurred_at""",
            [team],
        ).fetchall()
    assert parts == [("billing.usage_ledger_2031_03",), ("billing.usage_ledger_2031_04",)]


def test_the_next_months_are_ready(database: Database) -> None:
    with database.transaction("ingester") as ingester:
        ingester.execute("SELECT billing.prepare_months()")

    india = datetime.now(UTC) + timedelta(hours=5, minutes=30)
    wanted = [
        date(india.year + (india.month - 1 + ahead) // 12, (india.month - 1 + ahead) % 12 + 1, 1) for ahead in range(3)
    ]
    with database.connect("postgres") as administrator:
        for month in wanted:
            name = f"billing.usage_ledger_{month:%Y_%m}"
            assert administrator.execute("SELECT to_regclass(%s) IS NOT NULL", [name]).fetchone() == (True,), name


def test_what_a_team_has_spent(database: Database, team: str) -> None:
    day = datetime(2032, 5, 14, 18, 30, tzinfo=UTC)
    month = datetime(2032, 4, 30, 18, 30, tzinfo=UTC)
    second = timedelta(seconds=1)
    moments = {day: 1, day - second: 10, month: 100, month - second: 1000}
    add(database, *[record(team, occurred_at=at.isoformat(), cost_micro_inr=cost) for at, cost in moments.items()])

    with database.transaction("ingester") as ingester:
        rows = ingester.execute("SELECT * FROM billing.spent(%s, %s)", [day, month]).fetchall()
        later = ingester.execute("SELECT * FROM billing.spent(%s, %s)", [day + timedelta(days=9)] * 2).fetchall()

    assert [row[1:] for row in rows if str(row[0]) == team] == [(1, 15, 111, 45, 1111, 60)]
    assert [row[1:] for row in later if str(row[0]) == team] == [(0, 0, 0, 0, 1111, 60)]


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"cost_micro_inr": -1}, CheckViolation),
        ({"input_tokens": -1}, CheckViolation),
        ({"output_tokens": -1}, CheckViolation),
        ({"price_id": None}, NotNullViolation),
        ({"occurred_at": None}, DataError),
    ],
)
def test_a_wrong_record_is_refused_with_its_whole_delivery(
    database: Database, team: str, change: dict[str, object], error: type[psycopg.Error]
) -> None:
    with pytest.raises(error):
        add(database, record(team), record(team, **change))

    assert count_rows(database, team) == 0
    assert read_hours(database, team) == []


@pytest.mark.parametrize("user", ["ingester", "control_app", "control_platform"])
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE billing.usage_ledger SET cost_micro_inr = 0",
        "DELETE FROM billing.usage_ledger",
        "INSERT INTO billing.usage_hour SELECT now(), gen_random_uuid(), gen_random_uuid(), 1, 1, 1, 1",
        "UPDATE billing.usage_hour SET cost_micro_inr = 0",
        "SELECT billing.add_month(now())",
    ],
)
def test_nobody_can_change_what_is_written(database: Database, user: str, statement: str) -> None:
    with pytest.raises(InsufficientPrivilege), database.transaction(user) as connection:
        connection.execute(statement.encode())


def test_only_the_ingester_can_add(database: Database, team: str) -> None:
    for user in ["control_app", "control_platform", "gateway"]:
        with pytest.raises(InsufficientPrivilege), database.transaction(user) as connection:
            connection.execute("SELECT billing.add_usage(%s)", [json.dumps([record(team)])])


def test_a_team_sees_only_its_own_spend(database: Database, team: str) -> None:
    other = str(uuid.uuid4())
    add(database, record(team), record(other))

    for table in [b"billing.usage_ledger", b"billing.usage_hour"]:
        query = b"SELECT DISTINCT team_id::text FROM " + table
        with database.transaction("control_app", uuid.UUID(team)) as app:
            assert app.execute(query).fetchall() == [(team,)]
        with database.transaction("control_app") as app:
            assert app.execute(query).fetchall() == []
        with database.transaction("control_platform") as platform:
            assert {(team,), (other,)} <= set(platform.execute(query).fetchall())


def test_the_parts_of_the_ledger_are_closed(database: Database) -> None:
    # The rules of the ledger would not count for them.
    india = NOW + timedelta(hours=5, minutes=30)
    for user in ["ingester", "control_app", "control_platform"]:
        with pytest.raises(InsufficientPrivilege), database.transaction(user) as connection:
            connection.execute(f"SELECT FROM billing.usage_ledger_{india:%Y_%m}".encode())
