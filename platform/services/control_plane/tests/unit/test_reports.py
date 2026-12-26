"""When a report begins, and how its two halves come together."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from control_plane.domain.reports import (
    STEPS,
    Span,
    Sums,
    Traffic,
    Use,
    Window,
    choose_window,
    put_together,
    whole_days,
)
from control_plane.domain.usage_report import INDIA


@pytest.mark.parametrize(
    ("span", "begin", "step"),
    [
        ("hour", datetime(2026, 12, 24, 23, 11, tzinfo=INDIA), timedelta(minutes=1)),
        ("day", datetime(2026, 12, 24, 1, 0, tzinfo=INDIA), timedelta(hours=1)),
        ("week", datetime(2026, 12, 18, 6, 0, tzinfo=INDIA), timedelta(hours=6)),
        ("month", datetime(2026, 11, 26, 0, 0, tzinfo=INDIA), timedelta(days=1)),
    ],
)
def test_ten_minutes_after_midnight_in_india(span: Span, begin: datetime, step: timedelta) -> None:
    now = datetime(2026, 12, 24, 18, 40, 30, tzinfo=UTC)
    window = choose_window(span, now)
    assert (window.begin, window.step) == (begin, step)
    last = window.times()[-1]
    assert last <= now < last + step


def test_a_moment_that_begins_a_step_belongs_to_it() -> None:
    noon = datetime(2026, 12, 25, 12, 0, tzinfo=INDIA)
    for span in STEPS:
        assert choose_window(span, noon).times()[-1] == noon if span != "month" else True
    assert choose_window("month", noon).times()[-1] == datetime(2026, 12, 25, tzinfo=INDIA)


@pytest.mark.parametrize(("last", "steps"), [(date(2026, 12, 24), 1), (date(2027, 1, 2), 10)])
def test_days_that_somebody_names_both_count(last: date, steps: int) -> None:
    window = whole_days(date(2026, 12, 24), last)
    assert window == Window(datetime(2026, 12, 24, tzinfo=INDIA), timedelta(days=1), steps)
    assert window.end == datetime(last.year, last.month, last.day, tzinfo=INDIA) + timedelta(days=1)


def test_both_halves_come_together() -> None:
    begin = datetime(2026, 12, 25, tzinfo=INDIA)
    window = Window(begin, timedelta(hours=1), 3)
    dining, payments, unknown = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    refused = Traffic(requests=4)
    traffic = Sums(
        total=Traffic(requests=9, errors=1, p50_ms=40),
        by_time={begin.astimezone(UTC): Traffic(requests=9)},  # the database speaks UTC
        by_team={dining: Traffic(requests=5), payments: refused},
        by_model={"small": Traffic(requests=5), "": refused},
    )
    use = Sums(
        total=Use(tokens=70, spent_micro_inr=700),
        by_time={begin + timedelta(hours=2): Use(spent_micro_inr=700)},
        by_team={payments: Use(spent_micro_inr=700), unknown: Use(spent_micro_inr=1)},
        by_model={"large": Use(tokens=70, spent_micro_inr=600), "small": Use(tokens=9, spent_micro_inr=100)},
    )
    overview = put_together(window, traffic, use, {dining: "Dining", payments: "Payments"})

    assert overview.has_traces
    assert (overview.begin, overview.step_seconds) == (begin, 3600)
    assert (overview.total.requests, overview.total.spent_micro_inr, overview.total.p50_ms) == (9, 700, 40)
    assert [(one.requests, one.spent_micro_inr) for one in overview.points] == [(9, 0), (0, 0), (0, 700)]
    assert [(one.model, one.requests, one.tokens) for one in overview.models] == [
        ("large", 0, 70),  # the most expensive first
        ("small", 5, 9),  # in both halves
        (None, 4, 0),
    ]
    assert [(one.team, one.requests, one.spent_micro_inr) for one in overview.teams] == [
        ("Payments", 4, 700),
        ("Dining", 5, 0),
    ]


def test_a_step_in_which_nothing_happened() -> None:
    begin = datetime(2026, 12, 25, tzinfo=INDIA)
    overview = put_together(Window(begin, timedelta(hours=1), 1), None, Sums(Use(), {}, {}, {}), {})
    waits = {"p50_ms": None, "p95_ms": None, "p99_ms": None}
    counts = {"requests": 0, "errors": 0, "cache_hits": 0, "fallbacks": 0, "tokens": 0, "spent_micro_inr": 0}
    assert [point.model_dump() for point in overview.points] == [{"at": begin, **counts, **waits}]


def test_without_the_traces_the_money_is_still_there() -> None:
    window = Window(datetime(2026, 12, 25, tzinfo=INDIA), timedelta(hours=1), 1)
    overview = put_together(window, None, Sums(Use(spent_micro_inr=5), {}, {}, {}), {})
    assert (overview.has_traces, overview.total.spent_micro_inr, overview.total.requests) == (False, 5, 0)
    assert overview.total.p95_ms is None


def test_a_number_that_is_missing_is_promised_as_null() -> None:
    """The console's program is checked against this description. It may rely on the field, and must expect a null."""
    description = Traffic.model_json_schema(mode="serialization")
    assert set(description["required"]) == set(description["properties"])
    assert {"type": "null"} in description["properties"]["p95_ms"]["anyOf"]
