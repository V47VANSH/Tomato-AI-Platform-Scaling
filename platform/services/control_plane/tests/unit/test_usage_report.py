from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from control_plane.domain.usage_report import Line, Spend, Traffic, as_rupees, as_table, begin_and_end, make_lines

A, B, C = (UUID(int=number) for number in (1, 2, 3))


def traffic(team: UUID | None, requests: int = 10) -> Traffic:
    return Traffic(team, requests, errors=1, fallbacks=2, p50_ms=120.4, p95_ms=1500.6)


def test_both_days_count_and_begin_in_india() -> None:
    begin, end = begin_and_end(date(2026, 12, 24), date(2026, 12, 31))

    assert begin == datetime(2026, 12, 23, 18, 30, tzinfo=UTC)
    assert end == datetime(2026, 12, 31, 18, 30, tzinfo=UTC)


def test_the_most_expensive_team_comes_first_and_the_sum_last() -> None:
    spend = [Spend(A, "Ads", 1, 10, 5), Spend(B, "Support", 2, 20, 7), Spend(C, "Aaa", 3, 30, 5)]
    both, support = traffic(None), traffic(B)

    lines = make_lines(spend, [both, support])

    assert lines == [
        Line("Support", 10, 20, 7, support),
        Line("Aaa", 3, 30, 5, None),
        Line("Ads", 1, 10, 5, None),
        Line("all teams", 14, 60, 17, both),
    ]


def test_a_team_that_was_only_refused_is_shown() -> None:
    refused, together = traffic(A, 4), traffic(None, 4)

    assert make_lines([], [refused, together]) == [Line(str(A), 4, 0, 0, refused), Line("all teams", 4, 0, 0, together)]


def test_nothing_at_all() -> None:
    assert make_lines([], []) == [Line("all teams", 0, 0, 0, None)]


def test_the_table() -> None:
    table = as_table([Line("Support", 1234, 5, 2_500_000, traffic(A)), Line("all teams", 1, 0, 0, None)])

    assert table.splitlines() == [
        "team       requests  tokens    spent     p50       p95  errors  fallbacks",
        "Support       1,234       5  ₹2.5000  120 ms  1,501 ms   10.0%          2",
        "all teams         1       0  ₹0.0000       -         -       -          -",
    ]


@pytest.mark.parametrize(("micro_inr", "expected"), [(1, "₹0.0000"), (150, "₹0.0002"), (1_234_567_890, "₹1,234.5679")])
def test_rupees(micro_inr: int, expected: str) -> None:
    assert as_rupees(micro_inr) == expected
