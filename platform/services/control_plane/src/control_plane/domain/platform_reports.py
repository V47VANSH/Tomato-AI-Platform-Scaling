"""What an assistant may ask our own server with tools, and how the answer reads (docs/decisions/0068).

"Which team spent the most yesterday?" becomes  {"from": "yesterday", "by": "team"}.
"""

import json
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from control_plane.domain.numbers import NumberLine
from control_plane.domain.problems import Invalid
from control_plane.domain.reports import Numbers, Overview, Traffic, Window, whole_days

Report = Literal["spend_and_usage", "delay_and_errors"]
Grouping = Literal["team", "model", "day", "application", "agent", "person"]
FROM_THE_LEDGER: frozenset[Grouping] = frozenset({"team", "model", "day"})

MOST_DAYS = 92
MOST_LINES = 50  # an assistant pays for every word that it reads
MICRO = 1_000_000


class ReportQuestion(BaseModel):
    """The words that a model writes. They are never a query for a database."""

    model_config = ConfigDict(extra="forbid")

    first: Annotated[date | Literal["today", "yesterday"], Field(alias="from")] = "today"
    last: Annotated[date | Literal["today", "yesterday"] | None, Field(alias="to")] = None  # None: only the first day
    by: Grouping | None = None  # None: teams if there are several, and otherwise models
    team: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""  # empty: all that are allowed

    def read_window(self, today: date) -> Window:
        first = as_day(self.first, today)
        last = first if self.last is None else as_day(self.last, today)
        if last < first:
            raise Invalid('"from" has to be the earlier day.')
        if first > today:
            raise Invalid(f"That day is still to come. Today is {today}.")
        if (last - first).days >= MOST_DAYS:
            raise Invalid(f"At most {MOST_DAYS} days at once, please.")
        return whole_days(first, min(last, today))


def as_day(word: date | str, today: date) -> date:
    if isinstance(word, date):
        return word
    return today if word == "today" else today - timedelta(days=1)


def read_question(arguments: Mapping[str, Any]) -> ReportQuestion:
    try:
        return ReportQuestion.model_validate(arguments)
    except ValidationError as error:
        first = error.errors()[0]
        raise Invalid(f'"{first["loc"][0] if first["loc"] else "the question"}": {first["msg"]}.') from error


def write_overview(report: Report, by: Grouping, window: Window, overview: Overview) -> str:
    """Money comes from the ledger, everything else from the traces."""
    named: list[tuple[str, Numbers]]
    match by:
        case "team":
            named = [(line.team, line) for line in overview.teams]
        case "model":
            named = [(line.model or "no model answered", line) for line in overview.models]
        case _:
            named = [(point.at.date().isoformat(), point) for point in overview.points]
    if report == "spend_and_usage":
        lines = [{by: name, **describe_use(line)} for name, line in named]
        return write(by, window, lines, describe_use(overview.total))
    if not overview.has_traces:
        raise Invalid("Delays and errors cannot be read right now. What was spent can.")
    slowest_first = named if by == "day" else sorted(named, key=lambda one: one[1].p95_ms or 0, reverse=True)
    lines = [{by: name, **describe_traffic(line)} for name, line in slowest_first]
    return write(by, window, lines, describe_traffic(overview.total))


def write_numbers(report: Report, by: Grouping, window: Window, found: Iterable[NumberLine]) -> str:
    """For what the ledger does not know: applications, agents and people."""
    if report == "delay_and_errors":
        return write(by, window, [{by: line.name or "unknown", **describe_waiting(line)} for line in found])
    return write(by, window, [{by: line.name or "unknown", **describe_cost(line)} for line in found])


def write(
    by: Grouping, window: Window, lines: list[dict[str, object]], total: Mapping[str, object] | None = None
) -> str:
    days = window.times()
    answer: dict[str, object] = {
        "from": days[0].date().isoformat(),
        "to": days[-1].date().isoformat(),
        "days_are": "days in India, 00:00 to 24:00",
    }
    if total is not None:
        answer["all_together"] = total
    shown = lines[:MOST_LINES] if by != "day" else lines
    if len(shown) < len(lines):
        answer["left_out"] = f"{len(lines) - len(shown)} more lines, each smaller than those shown"
    answer["lines"] = shown
    return json.dumps(answer, ensure_ascii=False, indent=1)


def as_inr(micro: int) -> float:
    """Exact: one small answer costs a few thousandths of a rupee."""
    return round(micro / MICRO, 6)


def describe_use(numbers: Numbers) -> dict[str, object]:
    return {
        "spent_inr": as_inr(numbers.spent_micro_inr),
        "tokens": numbers.tokens,
        "requests": numbers.requests,
        "answered_from_the_cache": numbers.cache_hits,
    }


def describe_traffic(numbers: Traffic) -> dict[str, object]:
    return {
        "requests": numbers.requests,
        "errors": numbers.errors,
        "needed_another_provider": numbers.fallbacks,
        "half_answered_within_ms": as_ms(numbers.p50_ms),
        "95_of_100_answered_within_ms": as_ms(numbers.p95_ms),
    }


def as_ms(value: float | None) -> int | None:
    return None if value is None else round(value)


def describe_cost(line: NumberLine) -> dict[str, object]:
    return {
        "spent_inr": as_inr(line.cost_micro_inr),
        "tokens": line.input_tokens + line.output_tokens,
        "requests": line.requests,
        "calls_of_tools": line.tool_calls,
    }


def describe_waiting(line: NumberLine) -> dict[str, object]:
    return {
        "requests": line.requests,
        "refused": line.refused,
        "errors": line.failed,
        "average_ms": round(line.average_ms),
    }
