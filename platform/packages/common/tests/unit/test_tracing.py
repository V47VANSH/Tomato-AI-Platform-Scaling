import re

import pytest
from tomato_common.tracing import choose_trace_id


def test_the_callers_trace_is_continued() -> None:
    header = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"

    assert choose_trace_id(header) == "4bf92f3577b34da6a3ce929d0e0e4736"


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        "not a trace",
        "00-" + "0" * 32 + "-00f067aa0ba902b7-01",
        "00-" + "a" * 31 + "-00f067aa0ba902b7-01",
        "00-" + "a" * 33 + "-00f067aa0ba902b7-01",
        "00-" + "A" * 32 + "-00f067aa0ba902b7-01",  # the standard allows only small letters
        "01-" + "a" * 32 + "-00f067aa0ba902b7-01",
        "00-" + "a" * 32 + "-00f067aa0ba902b7",
        '00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01\n{"level": "forged"}',
    ],
)
def test_anything_else_starts_a_new_trace(header: str | None) -> None:
    trace_id = choose_trace_id(header)

    assert re.fullmatch(r"[0-9a-f]{32}", trace_id)
    assert trace_id not in (header or "")


def test_new_traces_differ() -> None:
    assert choose_trace_id(None) != choose_trace_id(None)
