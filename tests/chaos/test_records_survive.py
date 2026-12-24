"""Every answer must be in the ledger exactly once, whatever stops or forgets.

What the callers were told is compared with what the ledger and the traces say.
"""

import re
import time
from collections.abc import Callable, Iterator

import pytest
from callers import Seen, callers_who_keep_asking
from services import GATEWAYS, compose, create_test_team, query, start_everything

Totals = tuple[int, int]  # answers, and their tokens


@pytest.fixture
def key() -> Iterator[str]:
    """A new team for each test, so that nothing else is in its ledger."""
    start_everything()
    yield create_test_team()
    start_everything()


def read_ledger(key: str) -> Totals:
    assert re.fullmatch(r"[A-Za-z0-9_-]+", key)
    count, tokens = query(
        "tomato",
        "SELECT count(*), coalesce(sum(input_tokens + output_tokens), 0) FROM billing.usage_ledger "  # noqa: S608
        f"JOIN control.api_keys ON api_keys.id = api_key_id WHERE prefix = '{key[:8]}'",
    ).split("|")
    return int(count), int(tokens)


def read_team(key: str) -> str:
    return query("tomato", f"SELECT team_id FROM control.api_keys WHERE prefix = '{key[:8]}'")  # noqa: S608


def wait_until(is_true: Callable[[], bool], seconds: float) -> bool:
    end = time.monotonic() + seconds
    while not is_true():
        if time.monotonic() > end:
            return False
        time.sleep(1)
    return True


def expect_all(key: str, seen: Seen, seconds: float = 30) -> None:
    assert seen.failures == []
    expected = (seen.answers, seen.tokens)
    assert wait_until(lambda: read_ledger(key) == expected, seconds), (read_ledger(key), expected)


def test_the_ledger_and_the_traces_say_what_the_callers_saw(key: str) -> None:
    with callers_who_keep_asking(key) as seen:
        time.sleep(3)

    expect_all(key, seen)
    team = read_team(key)
    traces = f"SELECT count(*), sum(input_tokens + output_tokens) FROM telemetry.traces WHERE team_id = '{team}'"  # noqa: S608
    summary = f"SELECT sum(requests) FROM telemetry.traffic_minute WHERE team_id = '{team}'"  # noqa: S608
    assert wait_until(lambda: query("tomato_telemetry", traces) == f"{seen.answers}|{seen.tokens}", 10)
    assert query("tomato_telemetry", summary) == str(seen.answers)
    assert seen.answers > 50


@pytest.mark.parametrize("service", ["ingester", "postgres", "redis"])
def test_records_wait_while_a_service_is_away(key: str, service: str) -> None:
    with callers_who_keep_asking(key) as seen:
        compose("stop", service)
        time.sleep(8)
        compose("start", service)
        time.sleep(5)

    expect_all(key, seen, 60)


def test_an_ingester_that_dies_counts_nothing_twice(key: str) -> None:
    with callers_who_keep_asking(key) as seen:
        for _ in range(3):
            compose("kill", "ingester")
            compose("start", "ingester")
            time.sleep(2)

    expect_all(key, seen, 120)  # another one takes over after a minute what the dead one had received


def test_what_redis_forgets_comes_back_from_the_ledger_and_the_journal(key: str) -> None:
    """Takes about seven minutes: a journal file rests for five before it is compared."""
    compose("stop", "ingester")  # so that records really wait in Redis and are lost
    with callers_who_keep_asking(key) as seen:
        time.sleep(2)
        compose("exec", "-T", "redis", "redis-cli", "FLUSHALL")
        time.sleep(2)
        compose("start", "ingester")
        time.sleep(5)
    assert seen.failures == []
    assert wait_until(lambda: read_ledger(key)[0] > 0, 30)
    time.sleep(5)
    assert read_ledger(key)[0] < seen.answers, "nothing was lost, so this test shows nothing"

    compose("restart", *GATEWAYS)  # ends their files. Also a file of an earlier run must be compared

    expect_all(key, seen, 60 * 8)


def test_an_emptied_redis_does_not_give_back_a_spent_budget(key: str) -> None:
    with callers_who_keep_asking(key) as seen:
        time.sleep(2)
    expect_all(key, seen)
    counter = f"tomato:bud:{{{read_team(key)}}}:total"

    compose("exec", "-T", "redis", "redis-cli", "FLUSHALL")

    def read_tokens() -> str:
        return compose("exec", "-T", "redis", "redis-cli", "HGET", counter, "spent_tokens").strip()

    assert wait_until(lambda: read_tokens() == str(seen.tokens), 15), read_tokens()
