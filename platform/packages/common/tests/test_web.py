"""What every service does around a request. The app here is a small one, made only for these tests."""

import io
import json
import logging
import re
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tomato_common.logs import configure_logs, log_crash
from tomato_common.redaction import Redactor
from tomato_common.web import add_metrics_page, create_app

KNOWN_SECRET = "an-invented-secret-of-this-service"
OTHER_SECRET = "tmt_InventedKeyOfSomeCaller"
PHONE = "98765 43210"

logger = logging.getLogger("test")


@pytest.fixture
def log() -> Iterator[io.StringIO]:
    """Everything the service writes to its log during one test."""
    root = logging.getLogger()
    handlers, level = root.handlers, root.level
    output = io.StringIO()
    configure_logs("test-service", "DEBUG", Redactor([KNOWN_SECRET]), output)
    yield output
    root.handlers, root.level = handlers, level


@pytest.fixture
def app(log: io.StringIO) -> FastAPI:
    app = create_app("Test")
    add_metrics_page(app)

    @app.get("/teams/{team_id}")
    async def read_team(team_id: str) -> dict[str, str]:
        logger.info("reading a team", extra={"team": team_id, "input_tokens": 12})
        return {"team": team_id}

    @app.get("/leaks")
    async def leak() -> None:
        logger.warning("known %s and other %s", KNOWN_SECRET, OTHER_SECRET)
        logger.warning("fields", extra={"details": {"api_key": "short", "note": f"call {PHONE}"}})
        raise RuntimeError(f"could not use {KNOWN_SECRET} or {OTHER_SECRET} for {PHONE}")

    return app


def read_lines(log: io.StringIO) -> list[dict[str, object]]:
    return [json.loads(line) for line in log.getvalue().splitlines()]


def test_planted_secrets_are_never_written(app: FastAPI, log: io.StringIO, capsys: pytest.CaptureFixture[str]) -> None:
    client = TestClient(app)
    client.get("/leaks", params={"key": OTHER_SECRET}, headers={"Authorization": f"Bearer {OTHER_SECRET}"})
    client.get(f"/no-such-page/{OTHER_SECRET}")
    log_crash(ValueError, ValueError(f"wrong password {KNOWN_SECRET}"), None)
    logger.info("a mistake in a log call: %d", KNOWN_SECRET)

    # Also what bypassed the log and went straight to the terminal.
    terminal = capsys.readouterr()
    everything = log.getvalue() + terminal.out + terminal.err
    assert "could not use [hidden] or [hidden] for [phone]" in everything  # the error itself is there
    assert "wrong password [hidden]" in everything
    assert "a mistake in a log call: %d (the arguments" in everything
    for planted in (KNOWN_SECRET, OTHER_SECRET, PHONE):
        assert planted not in everything


def test_an_error_tells_the_caller_only_an_id(app: FastAPI, log: io.StringIO) -> None:
    answer = TestClient(app).get("/leaks")

    assert answer.status_code == 500
    assert answer.json() == {"detail": "Internal error", "trace_id": answer.headers["X-Trace-Id"]}
    failures = [line for line in read_lines(log) if line["message"] == "a request failed"]
    assert [line["trace_id"] for line in failures] == [answer.headers["X-Trace-Id"]]


def test_all_lines_of_a_request_share_the_callers_trace(app: FastAPI, log: io.StringIO) -> None:
    trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    answer = TestClient(app).get("/teams/7", headers={"traceparent": f"00-{trace_id}-00f067aa0ba902b7-01"})

    assert answer.headers["X-Trace-Id"] == trace_id
    ours = [line for line in read_lines(log) if line["logger"] in ("test", "tomato_common.web")]
    assert [line["message"] for line in ours] == ["reading a team", "a request was answered"]
    assert {line["trace_id"] for line in ours} == {trace_id}


def test_the_log_line_of_a_request(app: FastAPI, log: io.StringIO) -> None:
    TestClient(app).get("/teams/7?note=private")

    assert "private" not in log.getvalue()  # neither in our line nor in one from a library
    line = read_lines(log)[-1]
    assert line["service"] == "test-service"
    assert line["level"] == "INFO"
    assert line["route"] == "GET /teams/{team_id}"
    assert line["status"] == 200
    assert isinstance(line["duration_ms"], float)


def test_a_line_break_cannot_forge_a_second_line(log: io.StringIO) -> None:
    logger.info('first\n{"level": "INFO", "message": "forged"}')

    assert len(read_lines(log)) == 1


def test_health_checks_do_not_fill_the_log(app: FastAPI, log: io.StringIO) -> None:
    assert TestClient(app).get("/health").json() == {"status": "ok"}

    assert [line["level"] for line in read_lines(log) if line["logger"] == "tomato_common.web"] == ["DEBUG"]


def test_requests_are_counted_by_route_and_not_by_address(app: FastAPI) -> None:
    client = TestClient(app)
    for address in ("/teams/1", "/teams/2", "/no-such-page/1", "/no-such-page/2"):
        client.get(address)

    metrics = client.get("/metrics").text
    assert re.search(r'http_requests_total\{route="GET /teams/\{team_id\}",status="200"\} \d', metrics)
    assert re.search(r'http_requests_total\{route="unknown address",status="404"\} \d', metrics)
    assert "/teams/1" not in metrics
    assert "no-such-page" not in metrics
