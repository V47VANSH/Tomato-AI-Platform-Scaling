import json
import logging
import sys

import pytest
from tomato_common.logs import JsonLineFormatter, read_message
from tomato_common.redaction import HIDDEN, Redactor
from tomato_common.tracing import current_trace_id


def make_record(message: object = "hello", *arguments: object, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("a.logger", logging.WARNING, "file.py", 1, message, arguments, None)
    vars(record).update(extra)
    record.created = 1797955590.1234  # 2026-12-22 16:06:30 UTC
    return record


def write(record: logging.LogRecord) -> dict[str, object]:
    line = JsonLineFormatter("a-service", Redactor()).format(record)
    fields: dict[str, object] = json.loads(line)
    return fields


def test_a_line_has_exactly_these_fields() -> None:
    assert write(make_record()) == {
        "time": "2026-12-22T16:06:30.123+00:00",
        "level": "WARNING",
        "service": "a-service",
        "logger": "a.logger",
        "message": "hello",
        "trace_id": None,
    }


def test_the_trace_of_the_request_is_added() -> None:
    before = current_trace_id.set("4bf92f3577b34da6a3ce929d0e0e4736")
    try:
        assert write(make_record())["trace_id"] == "4bf92f3577b34da6a3ce929d0e0e4736"
    finally:
        current_trace_id.reset(before)


def test_details_become_fields_and_are_cleaned() -> None:
    line = write(make_record(team_id="7", api_key="anything", color_message="\x1b[31mred"))

    assert (line["team_id"], line["api_key"]) == ("7", HIDDEN)
    assert "color_message" not in line  # uvicorn's coloured copy


def test_an_error_is_written_with_its_traceback() -> None:
    try:
        raise ValueError("no such team")
    except ValueError:
        record = make_record()
        record.exc_info = sys.exc_info()

    error = str(write(record)["error"])
    assert error.startswith("Traceback")
    assert error.endswith("ValueError: no such team")


def test_text_in_other_scripts_stays_readable() -> None:
    assert "नमस्ते" in JsonLineFormatter("a-service", Redactor()).format(make_record("नमस्ते"))


@pytest.mark.parametrize(
    ("message", "arguments", "expected"),
    [
        ("plain", (), "plain"),
        ("%s of %d", ("one", 2), "one of 2"),
        ("%d teams", ("many",), "%d teams (the arguments of this log message do not fit)"),
        ("%s and %s", ("one",), "%s and %s (the arguments of this log message do not fit)"),
        ("%(name)s", ({"other": 1},), "%(name)s (the arguments of this log message do not fit)"),
        ("%z", ("one",), "%z (the arguments of this log message do not fit)"),
    ],
)
def test_a_message_with_wrong_arguments_is_still_written(
    message: str, arguments: tuple[object, ...], expected: str
) -> None:
    assert read_message(make_record(message, *arguments)) == expected
