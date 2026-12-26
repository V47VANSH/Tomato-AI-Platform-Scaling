"""What the Overview page shows."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from control_plane.domain.usage_report import INDIA

Span = Literal["hour", "day", "week", "month"]

# How long one step of the chart is, and how many there are. Each divides a day without a rest.
STEPS: dict[Span, tuple[timedelta, int]] = {
    "hour": (timedelta(minutes=1), 60),
    "day": (timedelta(hours=1), 24),
    "week": (timedelta(hours=6), 28),
    "month": (timedelta(days=1), 30),
}


@dataclass(frozen=True)
class Window:
    """The time that a report covers. Its last step is the one that is running now, so it is not complete."""

    begin: datetime
    step: timedelta
    steps: int

    @property
    def end(self) -> datetime:
        """Not in it any more. For a report about now, this is still to come."""
        return self.begin + self.steps * self.step

    def times(self) -> list[datetime]:
        return [self.begin + number * self.step for number in range(self.steps)]


def choose_window(span: Span, now: datetime) -> Window:
    """Steps begin at whole hours and days of India, like the budgets."""
    step, steps = STEPS[span]
    midnight = datetime.combine(now.astimezone(INDIA).date(), time(), INDIA)
    running = midnight + (now - midnight) // step * step
    return Window(running - (steps - 1) * step, step, steps)


def whole_days(first: date, last: date) -> Window:
    """Both days count. They are days of India, like those of the budgets."""
    return Window(datetime.combine(first, time(), INDIA), timedelta(days=1), (last - first).days + 1)


class Traffic(BaseModel):
    """From the traces."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)  # "no value" is written as null

    requests: int = 0
    errors: int = 0  # ours and the providers', not a caller's mistakes
    cache_hits: int = 0
    fallbacks: int = 0  # requests that needed another provider than the first
    p50_ms: float | None = None  # None: there were no requests
    p95_ms: float | None = None
    p99_ms: float | None = None


class Use(BaseModel):
    """From the ledger, the only place that knows about money."""

    tokens: int = 0
    spent_micro_inr: int = 0


class Numbers(Traffic, Use):
    pass


class Point(Numbers):
    at: datetime  # the beginning of the step


class ModelLine(Numbers):
    model: str | None  # None: nobody answered, or the request was refused


class TeamNumbers(Numbers):
    team_id: UUID
    team: str


class Overview(BaseModel):
    begin: datetime
    step_seconds: int
    has_traces: bool  # False: their database is away, and everything except money and tokens is missing
    total: Numbers
    points: list[Point]  # one for each step, also for those in which nothing happened
    models: list[ModelLine]
    teams: list[TeamNumbers]  # empty on the page of a single team


@dataclass
class Sums[Kind]:
    """The same numbers, added up in four ways."""

    total: Kind
    by_time: dict[datetime, Kind]
    by_team: dict[UUID, Kind]
    by_model: dict[str, Kind]


def put_together(window: Window, traffic: Sums[Traffic] | None, use: Sums[Use], names: dict[UUID, str]) -> Overview:
    """names: the teams that get a line of their own. traffic: None if nobody could read it."""
    seen = traffic or Sums(Traffic(), {}, {}, {})

    def both(one: Traffic | None, other: Use | None) -> dict[str, object]:
        return {**(one or Traffic()).model_dump(), **(other or Use()).model_dump()}

    models = [
        ModelLine(model=name or None, **both(seen.by_model.get(name), use.by_model.get(name)))
        for name in seen.by_model.keys() | use.by_model.keys()
    ]
    teams = [
        TeamNumbers(team_id=team, team=names[team], **both(seen.by_team.get(team), use.by_team.get(team)))
        for team in (seen.by_team.keys() | use.by_team.keys()) & names.keys()
    ]
    return Overview(
        begin=window.begin,
        step_seconds=int(window.step.total_seconds()),
        has_traces=traffic is not None,
        total=Numbers(**both(seen.total, use.total)),
        points=[Point(at=at, **both(seen.by_time.get(at), use.by_time.get(at))) for at in window.times()],
        models=sort_lines(models),
        teams=sort_lines(teams),
    )


def sort_lines[Line: Numbers](lines: Iterable[Line]) -> list[Line]:
    """The most expensive first. Those that cost nothing by their requests."""
    return sorted(lines, key=lambda line: (line.spent_micro_inr, line.requests), reverse=True)
