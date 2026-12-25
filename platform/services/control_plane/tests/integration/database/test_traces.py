"""Traces: added once, kept for a while, counted in ranges, and read only by whoever may."""

import json
import random
import uuid
from bisect import bisect
from datetime import UTC, datetime, timedelta

import pytest
from psycopg.errors import InsufficientPrivilege, IntegrityError

from .throwaway_server import Database

NOW = datetime.now(UTC).replace(second=30, microsecond=0)
PARTED = ["traces", "trace_attempts", "trace_bodies"]


def attempt(number: int, **changes: object) -> dict[str, object]:
    return {
        "attempt_no": number,
        "provider": "groq",
        "model": "groq/small",
        "outcome": "success",
        "status_code": 200,
        "breaker_state": "closed",
        "is_chaos": False,
        "latency_ms": 40,
        **changes,
    }


def trace(team: str, **changes: object) -> dict[str, object]:
    """A trace, as a gateway sends it."""
    return {
        "v": 1,
        "request_id": str(uuid.uuid4()),
        "team_id": team,
        "api_key_id": str(uuid.uuid4()),
        "actor_kind": "application",
        "actor_id": str(uuid.uuid4()),
        "application": "support-chat",
        "environment": "production",
        "kind": "live",
        "route": "default",
        "strategy": "fastest",
        "requested_model": "auto",
        "served_provider": "groq",
        "served_model": "groq/small",
        "status_code": 200,
        "is_stream": True,
        "cache_result": "miss",
        "fallback_count": 0,
        "attempts": [attempt(1)],
        "guardrail_actions": [{"kind": "phone", "count": 1}],
        "input_tokens": 10,
        "output_tokens": 5,
        "cost_micro_inr": 700,
        "overhead_ms": 3.5,
        "first_token_ms": 21,
        "total_ms": 42,
        "request_redacted": {"messages": [{"role": "user", "content": "call [PHONE_1]"}]},
        "response_redacted": {"content": "done"},
        "data_level": "confidential",
        "labels": {"region": "south"},
        "started_at": NOW.isoformat(),
        **changes,
    }


def add(telemetry: Database, *records: dict[str, object]) -> int:
    with telemetry.transaction("ingester") as ingester:
        row = ingester.execute("SELECT telemetry.add_traces(%s)", [json.dumps(records)]).fetchone()
        assert row is not None
        return int(row[0])


def read(telemetry: Database, team: str, query: str) -> list[tuple[object, ...]]:
    """Read as the team. Its rules leave only its own rows."""
    with telemetry.transaction("control_app", uuid.UUID(team)) as app:
        return app.execute(query.encode()).fetchall()


@pytest.fixture
def team() -> str:
    return str(uuid.uuid4())


def test_a_trace_counts_once_however_often_it_comes(telemetry: Database, team: str) -> None:
    one, other = trace(team), trace(team, attempts=[attempt(1, outcome="timeout"), attempt(2)])

    assert add(telemetry, one, one) == 1  # twice in one delivery
    assert add(telemetry, one, other) == 1
    assert add(telemetry, one, other) == 0
    assert add(telemetry) == 0

    counts = [read(telemetry, team, f"SELECT count(*) FROM telemetry.{table}") for table in PARTED]  # noqa: S608
    assert counts == [[(2,)], [(3,)], [(2,)]]
    assert read(telemetry, team, "SELECT requests FROM telemetry.traffic_minute") == [(2,)]


def test_every_field_arrives(telemetry: Database, team: str) -> None:
    everything = trace(
        team,
        parent_request_id=str(uuid.uuid4()),
        session_id="a session",
        on_behalf_of="a customer",
        agent_id=str(uuid.uuid4()),
        prompt_version_id=str(uuid.uuid4()),
        error_code="stream_broken",
    )
    sparse = trace(team, served_provider=None, served_model=None, first_token_ms=None, response_redacted=None)
    add(telemetry, everything, sparse)

    for sent in (everything, sparse):
        identity = f"WHERE request_id = '{sent['request_id']}'"
        [(saved,)] = read(telemetry, team, f"SELECT to_jsonb(traces) FROM telemetry.traces {identity}")  # noqa: S608
        assert isinstance(saved, dict)
        assert datetime.fromisoformat(saved.pop("started_at")) == NOW
        for name, value in saved.items():
            assert value == sent.get(name), name
        attempts = read(telemetry, team, f"SELECT to_jsonb(trace_attempts) FROM telemetry.trace_attempts {identity}")  # noqa: S608
        assert [set(attempt(1).items()) <= set(row[0].items()) for row in attempts if isinstance(row[0], dict)] == [
            True
        ]
        texts = f"SELECT request_redacted, response_redacted FROM telemetry.trace_bodies {identity}"  # noqa: S608
        bodies = read(telemetry, team, texts)
        assert bodies == [(sent["request_redacted"], sent["response_redacted"])]


def test_what_is_counted_in_a_minute(telemetry: Database, team: str) -> None:
    add(
        telemetry,
        trace(team),
        trace(team, fallback_count=2),
        trace(team, cache_result="semantic_hit"),
        trace(team, cache_result="exact_hit"),
        trace(team, error_code="stream_broken"),  # status 200, and still a failure
        trace(team, status_code=422, error_code="schema_validation_failed"),  # the caller's own affair
        trace(team, status_code=499, error_code="caller_left"),
        trace(team, status_code=503, error_code="all_providers_failed", served_model=None),
        trace(team, started_at=(NOW - timedelta(minutes=1)).isoformat()),
        trace(team, route="cheap"),
    )
    add(telemetry, trace(team, fallback_count=1))

    minute = NOW.replace(second=0)
    rows = read(
        telemetry,
        team,
        """SELECT minute, route, served_model, requests, errors, cache_hits, fallbacks
           FROM telemetry.traffic_minute ORDER BY minute, route, served_model""",
    )
    assert rows == [
        (minute - timedelta(minutes=1), "default", "groq/small", 1, 0, 0, 0),
        (minute, "cheap", "groq/small", 1, 0, 0, 0),
        (minute, "default", "", 1, 1, 0, 0),
        (minute, "default", "groq/small", 8, 1, 2, 2),
    ]


HOURS_FROM_MINUTES = """
SELECT date_trunc('hour', minute, 'Asia/Kolkata') AS hour, team_id, route, served_model, sum(requests)::bigint,
  sum(errors)::bigint, sum(cache_hits)::bigint, sum(fallbacks)::bigint, telemetry.sum_counts(latency_counts)
FROM telemetry.traffic_minute GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4
"""
HOURS = "SELECT * FROM telemetry.traffic_hour ORDER BY 1, 2, 3, 4"


def test_the_hours_say_the_same_as_the_minutes(telemetry: Database, team: str) -> None:
    """Several deliveries, each with several minutes and hours. The hours of India begin at half past in UTC."""
    half_past = NOW.replace(minute=30, second=0)
    for _ in range(2):
        add(
            telemetry,
            *[
                trace(team, started_at=(half_past + timedelta(minutes=late)).isoformat())
                for late in [-31, -1, 0, 5, 59]
            ],
            trace(team, started_at=half_past.isoformat(), fallback_count=1, cache_result="exact_hit", total_ms=7),
            trace(team, started_at=half_past.isoformat(), status_code=503, error_code="x", served_model=None),
        )
    hours = read(telemetry, team, HOURS)
    assert [(row[0], row[3], row[4]) for row in hours] == [
        (half_past - timedelta(hours=1), "groq/small", 4),
        (half_past, "", 2),
        (half_past, "groq/small", 8),
    ]
    assert hours == read(telemetry, team, HOURS_FROM_MINUTES)


def test_minutes_are_forgotten_after_a_week_and_hours_stay(telemetry: Database, team: str) -> None:
    add(telemetry, *[trace(team, started_at=(NOW - timedelta(days=days)).isoformat()) for days in [0, 6, 8]])
    with telemetry.transaction("ingester") as ingester:
        ingester.execute("SELECT telemetry.forget_minutes()")
    assert read(telemetry, team, "SELECT count(*) FROM telemetry.traffic_minute") == [(2,)]
    assert read(telemetry, team, "SELECT count(*) FROM telemetry.traffic_hour") == [(3,)]


def test_each_waiting_time_falls_into_its_range(telemetry: Database, team: str) -> None:
    # Exactly at a limit belongs to the next range.
    add(telemetry, *[trace(team, total_ms=time) for time in [0, 4.9, 5, 9.9, 42, 89_999, 90_000, 500_000]])
    add(telemetry, trace(team, total_ms=6))

    [(counts,)] = read(telemetry, team, "SELECT latency_counts FROM telemetry.traffic_minute")
    assert isinstance(counts, list)
    assert len(counts) == 27
    assert {place: count for place, count in enumerate(counts) if count} == {0: 2, 1: 3, 3: 1, 25: 1, 26: 2}


def test_a_percentile_from_counts_is_close_to_the_true_one(telemetry: Database, team: str) -> None:
    chance = random.Random(1)  # noqa: S311  the same numbers in every run
    times = sorted(chance.lognormvariate(6, 0.8) for _ in range(500))  # most near 400 ms, some for seconds
    # In two minutes and on two routes, so that counts must be added up first.
    add(
        telemetry,
        *[
            trace(
                team,
                total_ms=time,
                route=f"route {number % 2}",
                started_at=(NOW - timedelta(minutes=number % 3)).isoformat(),
            )
            for number, time in enumerate(times)
        ],
    )

    for share in (0.5, 0.95, 0.99):
        query = (
            f"SELECT telemetry.percentile(telemetry.sum_counts(latency_counts), {share}), telemetry.latency_limits()"  # noqa: S608
            " FROM telemetry.traffic_minute GROUP BY telemetry.latency_limits()"
        )
        [(estimate, limits)] = read(telemetry, team, query)
        true_one = times[int(share * len(times)) - 1]
        assert isinstance(estimate, float)
        assert isinstance(limits, list)
        assert bisect(limits, estimate) == bisect(limits, true_one)  # always the right range
        if share < 0.99:  # above p99 are only five, and nobody can know where in their range they are
            assert estimate == pytest.approx(true_one, rel=0.15)


@pytest.mark.parametrize(
    ("counts", "share", "expected"),
    [
        ("{}", 0.5, None),
        ("{0,0}", 0.5, None),
        ("{10}", 0.5, 2.5),  # half way through the range from 0 to 5
        ("{10,10}", 0.5, 5),
        ("{10,10}", 0.75, 7.5),
        ("{0,0,4}", 1, 25),
        ("{" + "0," * 26 + "3}", 0.95, 90_000),  # nobody knows how much longer
    ],
)
def test_the_borders_of_a_percentile(
    telemetry: Database, team: str, counts: str, share: float, expected: float | None
) -> None:
    assert read(telemetry, team, f"SELECT telemetry.percentile('{counts}', {share})") == [(expected,)]


def test_days_are_prepared_and_old_ones_dropped(telemetry: Database) -> None:
    def find_days(table: str) -> list[str]:
        with telemetry.connect("postgres") as administrator:
            rows = administrator.execute(
                "SELECT right(inhrelid::regclass::text, 10) FROM pg_inherits WHERE inhparent = %s::regclass ORDER BY 1",
                [f"telemetry.{table}"],
            )
            return [row[0] for row in rows]

    def name(days_ago: int) -> str:
        return f"{datetime.now(UTC) - timedelta(days=days_ago):%Y_%m_%d}"

    with telemetry.connect("postgres") as administrator:
        administrator.execute("SET ROLE function_owner")  # creates them in real life, and may drop only its own
        for table in PARTED:
            for days_ago in [92, 91, 90, 9, 8, 7]:
                administrator.execute(
                    "SELECT telemetry.add_day(%s, (now() AT TIME ZONE 'UTC')::date - %s)", [table, days_ago]
                )
    with telemetry.transaction("ingester") as ingester:
        ingester.execute("SELECT telemetry.prepare_days()")
        assert ingester.execute("SELECT telemetry.days_ready()").fetchone() == (7,)

    coming = [name(-ahead) for ahead in range(8)]
    # A moment 90 days ago is still wanted, so its whole day stays.
    assert set(find_days("traces")) >= {name(90), name(9), name(8), *coming}
    assert not {name(91), name(92)} & set(find_days("traces"))
    assert not {name(91), name(92)} & set(find_days("trace_attempts"))
    assert set(find_days("trace_bodies")) >= {name(7), *coming}
    assert not {name(8), name(9), name(90)} & set(find_days("trace_bodies"))


@pytest.mark.parametrize("only", ["nestloop", "hashjoin", "mergejoin"])
def test_days_are_prepared_whatever_plan_postgres_chooses(telemetry: Database, only: str) -> None:
    """With one plan it read the names of other tables as days. Which plan it takes depends on its statistics."""
    with telemetry.transaction("ingester") as ingester:
        for way in {"nestloop", "hashjoin", "mergejoin"} - {only}:
            ingester.execute(f"SET LOCAL enable_{way} = off".encode())
        ingester.execute("SELECT telemetry.prepare_days()")


def test_old_traces_after_a_long_outage(telemetry: Database, team: str) -> None:
    def at(days_ago: int) -> dict[str, object]:
        return trace(team, started_at=(NOW - timedelta(days=days_ago)).isoformat())

    assert add(telemetry, at(3), at(20), at(200)) == 2  # nobody would keep the last one

    assert read(telemetry, team, "SELECT count(*) FROM telemetry.trace_bodies") == [(1,)]


@pytest.mark.parametrize("table", [*PARTED, "traffic_minute", "traffic_hour"])
def test_a_team_sees_only_its_own_traces(telemetry: Database, team: str, table: str) -> None:
    other = str(uuid.uuid4())
    add(telemetry, trace(team), trace(other))
    query = f"SELECT DISTINCT team_id::text FROM telemetry.{table}"  # noqa: S608

    assert read(telemetry, team, query) == [(team,)]
    with telemetry.transaction("control_app") as app:
        assert app.execute(query.encode()).fetchall() == []


def test_the_platform_sees_all_traces_and_no_text(telemetry: Database, team: str) -> None:
    add(telemetry, trace(team))

    with telemetry.transaction("control_platform") as platform:
        for table in ["traces", "trace_attempts", "traffic_minute", "traffic_hour"]:
            query = f"SELECT count(*) > 0 FROM telemetry.{table} WHERE team_id = %s"  # noqa: S608
            assert platform.execute(query.encode(), [team]).fetchone() == (True,)
    with pytest.raises(InsufficientPrivilege), telemetry.transaction("control_platform") as platform:
        platform.execute("SELECT FROM telemetry.trace_bodies")


@pytest.mark.parametrize("wrong", [{}, {"started_at": None}, {"cache_result": None}])
def test_a_wrong_trace_is_refused_with_its_whole_delivery(
    telemetry: Database, team: str, wrong: dict[str, object]
) -> None:
    with pytest.raises(IntegrityError):  # the ingester knows by this kind of error that trying again is of no use
        add(telemetry, trace(team), trace(team, **wrong) if wrong else {})

    assert read(telemetry, team, "SELECT count(*) FROM telemetry.traces") == [(0,)]


@pytest.mark.parametrize("user", ["ingester", "control_app", "control_platform"])
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE telemetry.traces SET cost_micro_inr = 0",
        "DELETE FROM telemetry.trace_attempts",
        "DELETE FROM telemetry.trace_bodies",
        "UPDATE telemetry.traffic_minute SET errors = 0",
        "UPDATE telemetry.traffic_hour SET errors = 0",
        "SELECT telemetry.drop_old_days('traces', interval '0 days')",
        "SELECT telemetry.add_day('traces', DATE '2040-01-01')",
        f"SELECT FROM telemetry.trace_bodies_{NOW:%Y_%m_%d}",
    ],
)
def test_nobody_can_change_a_trace(telemetry: Database, user: str, statement: str) -> None:
    with pytest.raises(InsufficientPrivilege), telemetry.transaction(user) as connection:
        connection.execute(statement.encode())


@pytest.mark.parametrize("user", ["control_app", "control_platform"])
@pytest.mark.parametrize(
    "call", ["telemetry.add_traces('[]')", "telemetry.prepare_days()", "telemetry.forget_minutes()"]
)
def test_only_the_ingester_adds_traces_and_days(telemetry: Database, user: str, call: str) -> None:
    """These functions run with the rights of their owner, so whoever may call them can write."""
    with pytest.raises(InsufficientPrivilege), telemetry.transaction(user) as connection:
        connection.execute(f"SELECT {call}".encode())


def test_every_table_with_traces_has_row_rules(telemetry: Database) -> None:
    with telemetry.connect("postgres") as administrator:
        rows = administrator.execute(
            """SELECT relname FROM pg_class
               WHERE relnamespace = 'telemetry'::regnamespace AND relkind IN ('r', 'p')
                 AND NOT relrowsecurity AND relname <> 'alembic_version'"""
        ).fetchall()
    assert rows == []
