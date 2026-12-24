"""What each team used, spent and waited for."""

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import NamedTuple
from uuid import UUID
from zoneinfo import ZoneInfo

INDIA = ZoneInfo("Asia/Kolkata")  # days are those of the budgets


class Spend(NamedTuple):
    """From the ledger."""

    team_id: UUID
    team: str
    requests: int  # only those that cost something
    tokens: int
    micro_inr: int


class Traffic(NamedTuple):
    """From the summary of the traces."""

    team_id: UUID | None  # None: all teams together
    requests: int
    errors: int
    fallbacks: int
    p50_ms: float
    p95_ms: float


class Line(NamedTuple):
    team: str
    requests: int  # all of them if there are traces, also those that were refused
    tokens: int
    micro_inr: int
    traffic: Traffic | None  # None: there are no traces


def begin_and_end(first: date, last: date) -> tuple[datetime, datetime]:
    """Both days count."""
    return datetime.combine(first, time(), INDIA), datetime.combine(last + timedelta(days=1), time(), INDIA)


def make_lines(spend: Iterable[Spend], traffic: Iterable[Traffic]) -> list[Line]:
    """One line for each team, the most expensive first, and one for all together."""
    by_team = {one.team_id: one for one in traffic}
    together = by_team.pop(None, None)
    lines = []
    for one in sorted(spend, key=lambda one: (-one.micro_inr, one.team)):
        seen = by_team.pop(one.team_id, None)
        lines.append(Line(one.team, seen.requests if seen else one.requests, one.tokens, one.micro_inr, seen))
    # Such a team was only refused, or nobody answered it. It paid nothing, and is not in the ledger.
    lines += [Line(str(team_id), seen.requests, 0, 0, seen) for team_id, seen in by_team.items()]
    total = Line(
        "all teams",
        sum(line.requests for line in lines),
        sum(line.tokens for line in lines),
        sum(line.micro_inr for line in lines),
        together,
    )
    return [*lines, total]


def as_table(lines: Iterable[Line]) -> str:
    """For a terminal."""
    rows = [("team", "requests", "tokens", "spent", "p50", "p95", "errors", "fallbacks")]
    for line in lines:
        rows.append((line.team, f"{line.requests:,}", f"{line.tokens:,}", as_rupees(line.micro_inr), *describe(line)))
    widest_team, *widths = [max(len(cell) for cell in column) for column in zip(*rows, strict=True)]
    return "\n".join(
        "  ".join([team.ljust(widest_team), *(cell.rjust(width) for cell, width in zip(numbers, widths, strict=True))])
        for team, *numbers in rows
    )


def as_rupees(micro_inr: int) -> str:
    """Four digits after the point, because most requests cost less than a paisa.

    Decimal, because a float cannot hold 0.00015 exactly and would round it down.
    """
    return f"₹{Decimal(micro_inr).scaleb(-6):,.4f}"


def describe(line: Line) -> tuple[str, str, str, str]:
    if line.traffic is None:
        return ("-", "-", "-", "-")
    traffic = line.traffic
    return (
        f"{traffic.p50_ms:,.0f} ms",
        f"{traffic.p95_ms:,.0f} ms",
        f"{traffic.errors / traffic.requests:.1%}",
        f"{traffic.fallbacks:,}",
    )
