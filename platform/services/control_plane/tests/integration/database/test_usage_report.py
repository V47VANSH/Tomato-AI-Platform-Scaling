"""The report, from the records of both databases to the table in the terminal."""

from datetime import datetime, timedelta

import pytest
from control_plane.domain.usage_report import INDIA
from control_plane.operate import main

from .teams import create_team
from .test_traces import add as add_traces
from .test_traces import trace
from .test_usage_ledger import add as add_usage
from .test_usage_ledger import record
from .throwaway_server import Database, describe_environment

# Days of last year, which no other test uses.
DAY = datetime(datetime.now(INDIA).year - 1, 6, 15, tzinfo=INDIA)


@pytest.fixture(autouse=True)
def use_databases(database: Database, telemetry: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in describe_environment(database).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("CONTROL_PLANE_TELEMETRY_DATABASE_NAME", telemetry.name)


def read_report(capsys: pytest.CaptureFixture[str], *arguments: str) -> list[list[str]]:
    assert main(["report", *arguments]) == 0
    return [line.replace(" ms", "").split() for line in capsys.readouterr().out.splitlines()][1:]


def test_the_ledger_and_the_traces_come_together(
    database: Database, telemetry: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    today = datetime.now(INDIA).replace(hour=0, minute=0, second=0, microsecond=0)
    team = str(create_team(database).id)
    with database.transaction("control_platform") as platform:
        platform.execute("UPDATE control.teams SET name = 'Refunds' WHERE id = %s", [team])
    add_usage(database, record(team, cost_micro_inr=1_500_000, occurred_at=today.isoformat()))
    good = [trace(team, total_ms=150, started_at=today.isoformat()) for _ in range(3)]
    add_traces(telemetry, *good, trace(team, status_code=503, error_code="x", started_at=today.isoformat()))

    lines = read_report(capsys)

    [refunds] = [line for line in lines if line[0] == "Refunds"]
    assert refunds[:4] == ["Refunds", "4", "15", "₹1.5000"]
    assert refunds[6:] == ["25.0%", "0"]
    assert lines[-1][:2] == ["all", "teams"]


def test_both_days_count_and_no_other(database: Database, capsys: pytest.CaptureFixture[str]) -> None:
    team = str(create_team(database).id)
    moments = {1: DAY - timedelta(hours=1), 10: DAY, 100: DAY + timedelta(hours=47), 1000: DAY + timedelta(hours=48)}
    for amount, moment in moments.items():
        add_usage(database, record(team, cost_micro_inr=amount * 1_000_000, occurred_at=moment.isoformat()))

    first, last = DAY.date(), DAY.date() + timedelta(days=1)
    lines = read_report(capsys, "--from", str(first), "--to", str(last))

    assert [line[-5] for line in lines] == ["₹110.0000", "₹110.0000"]
    assert lines[-1] == ["all", "teams", "2", "30", "₹110.0000", "-", "-", "-", "-"]


def test_a_wrong_day_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["report", "--from", "yesterday"])
    assert "yesterday" in capsys.readouterr().err
