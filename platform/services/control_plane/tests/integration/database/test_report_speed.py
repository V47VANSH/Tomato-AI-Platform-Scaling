"""With a month of data for 40 busy teams, every page of the reports still opens at once."""

import time

import pytest
from control_plane.database import migrate, users
from control_plane.database.migrate import migrate_forwards

from .console import PLATFORM, ConsoleForTests, Person, run_console
from .throwaway_server import Database, create_database, make_settings

TEAMS = 40
SLOW = 1.5  # seconds. On our PC the slowest page takes a fifth of that, but the computers of GitHub are smaller

# 40 teams, 3 models each, every hour of a month: 86,400 rows in each of the two summaries.
FILL_MAIN = f"""
INSERT INTO control.teams (id, slug, name)
SELECT md5(team::text)::uuid, 'busy-' || team, 'Busy ' || team FROM generate_series(1, {TEAMS}) AS team;
INSERT INTO billing.usage_hour
SELECT hour, md5(team::text)::uuid, md5('model ' || model)::uuid, 1200, 900000, 300000, 5000000
FROM generate_series(date_trunc('hour', now(), 'Asia/Kolkata') - interval '30 days', now(), interval '1 hour') AS hour,
  generate_series(1, {TEAMS}) AS team, generate_series(1, 3) AS model;
"""  # noqa: S608  only a number of our own goes in
FILL_TRACES = f"""
INSERT INTO telemetry.traffic_hour
SELECT hour, md5(team::text)::uuid, 'default', 'model ' || model, 1200, 12, 100, 6,
  array_fill(0::bigint, ARRAY[8]) || array_fill(100::bigint, ARRAY[12]) || array_fill(0::bigint, ARRAY[7])
FROM generate_series(date_trunc('hour', now(), 'Asia/Kolkata') - interval '30 days', now(), interval '1 hour') AS hour,
  generate_series(1, {TEAMS}) AS team, generate_series(1, 3) AS model;
-- A new database has room from today on, and these traces are from the last 22 hours.
SELECT telemetry.add_day('traces', (now() AT TIME ZONE 'UTC')::date - 1);
INSERT INTO telemetry.traces
SELECT gen_random_uuid(), NULL, NULL, md5((number % {TEAMS} + 1)::text)::uuid, NULL, 'application', gen_random_uuid(),
  NULL, NULL, 'chat', 'production', 'live', 'default', 'fastest', 'auto', 'groq', 'model 1', NULL, 200,
  CASE WHEN number % 5000 = 0 THEN 'stream_broken' END, true, 'miss', 0, '[]', 700, 300, 5000, 3, 200, 900,
  now() - number * interval '0.4 seconds'
FROM generate_series(1, 200000) AS number;
"""  # noqa: S608


@pytest.fixture(scope="module")
def busy(server_port: int) -> Database:
    """Databases of its own, so that no other test has to wait for these rows."""
    main = create_database(server_port, "busy")
    migrate_forwards(main.migrator_address())
    traces = create_database(server_port, "busy_telemetry", users.TELEMETRY)
    migrate_forwards(traces.migrator_address(), migrate.TELEMETRY)
    for database, statements in ((main, FILL_MAIN), (traces, FILL_TRACES)):
        with database.connect("postgres") as administrator:
            administrator.execute(statements.encode())
            administrator.commit()
            administrator.autocommit = True
            administrator.execute("ANALYZE")
    return main


def test_every_page_opens_at_once(busy: Database) -> None:
    settings = make_settings(busy).model_copy(update={"telemetry_database_name": "busy_telemetry"})
    with run_console(busy, settings) as console:
        auditor = console.add_person("vera", PLATFORM, "Viewer")
        with busy.connect("postgres") as administrator:
            row = administrator.execute("SELECT id FROM control.teams WHERE slug = 'busy-1'").fetchone()
        assert row is not None
        team = f"/api/teams/{row[0]}"
        times = {
            page: measure(console, auditor, page)
            for page in (
                "/api/platform/overview?span=month",
                "/api/platform/overview?span=week",
                "/api/platform/overview?span=hour",
                "/api/platform/requests",
                "/api/platform/requests?only=errors",
                "/api/platform/requests?only=refused",  # there are none, so all of a day is read
                "/api/platform/teams",
                f"{team}/overview?span=month",
                f"{team}/requests?only=refused",
                f"{team}/budgets",
            )
        }
    print("\n" + "\n".join(f"{seconds * 1000:5.0f} ms  {page}" for page, seconds in times.items()))
    assert {page: seconds for page, seconds in times.items() if seconds > SLOW} == {}


def measure(console: ConsoleForTests, person: Person, page: str) -> float:
    """The best of three, because another test may run beside this one."""
    times = []
    for _ in range(3):
        begin = time.perf_counter()
        status, _ = console.ask(person, "GET", page)
        times.append(time.perf_counter() - begin)
        assert status == 200, page
    return min(times)
