"""Stop one service after the other, while people keep asking.

This tries what the outage table of docs/operations-v2.md promises.
"""

import time
from collections.abc import Iterator

import pytest
from callers import CALLERS, ask, callers_who_keep_asking, create_client
from openai import APIStatusError, OpenAI
from services import DOOR, GATEWAYS, compose, create_test_team, start_everything, wait_for_status

FIRST, SECOND = GATEWAYS.values()


@pytest.fixture(scope="module")
def key() -> str:
    start_everything()
    return create_test_team()


@pytest.fixture
def client(key: str) -> Iterator[OpenAI]:
    with create_client(key) as client:
        yield client


@pytest.fixture(autouse=True)
def everything_runs_again() -> Iterator[None]:
    yield
    start_everything()


def test_a_gateway_that_stops_loses_no_answer(key: str) -> None:
    """This is what every new version does."""
    with callers_who_keep_asking(key) as seen:
        for gateway in GATEWAYS:
            compose("stop", gateway)
            compose("start", gateway)
            wait_for_status(200, 30, GATEWAYS[gateway] + "/ready")
            time.sleep(2)  # until the proxy has noticed

    assert seen.failures == []
    assert seen.answers > 100


def test_a_gateway_that_dies_breaks_only_its_open_answers(key: str) -> None:
    with callers_who_keep_asking(key) as seen:
        compose("kill", "gateway-1")
        settled = time.monotonic() + 1
        time.sleep(5)

    assert len(seen.failures) <= CALLERS
    assert seen.count_after(settled) == 0, seen.failures
    assert seen.answers > 100


@pytest.mark.parametrize("service", ["control-plane", "postgres", "redis", "ingester"])
def test_without_this_service_nobody_notices(key: str, service: str) -> None:
    with callers_who_keep_asking(key) as seen:
        compose("stop", service)
        time.sleep(12)  # longer than the time after which gateways ask for new settings

    assert seen.failures == []
    assert seen.answers > 100


def test_a_gateway_starts_from_a_copy_when_the_others_are_away(key: str, client: OpenAI) -> None:
    for service in ("control-plane", "redis"):  # one more in each round
        compose("stop", service)
        # Not "start": that would also start the control plane again, because a gateway depends on it.
        compose("restart", "--no-deps", "--timeout", "0", *GATEWAYS)
        for address in GATEWAYS.values():
            wait_for_status(200, 15, address + "/ready")
            wait_for_status(400, 1, address, key)
        wait_for_status(503, 5, FIRST, "tmt_" + "0" * 43)  # it may be a new key, so it is not called wrong
        time.sleep(6)
        ask(client)


def test_all_providers_are_away_and_come_back(client: OpenAI) -> None:
    compose("stop", "mock-provider")
    begin = time.monotonic()
    with pytest.raises(APIStatusError) as error:
        ask(client)
    assert error.value.status_code == 503
    assert error.value.code == "all_providers_failed"
    assert int(error.value.response.headers["Retry-After"]) >= 1
    assert time.monotonic() - begin < 30

    compose("start", "mock-provider")
    deadline = time.monotonic() + 45  # a breaker may have opened, and waits 30 seconds
    while True:
        try:
            ask(client)
            break
        except APIStatusError:
            assert time.monotonic() < deadline
            time.sleep(1)


def test_a_revoked_key_stops_on_both_gateways() -> None:
    team = f"chaos-{time.time_ns()}"
    operate = ["exec", "-T", "control-plane", "python", "-m", "control_plane.operate"]
    compose(*operate, "create-team", team, "Made by a test")
    printed = compose(*operate, "create-key", team, "--application", "test")
    new_key = next(word for word in printed.split() if word.startswith("tmt_") and len(word) == 47)
    for address in (DOOR, FIRST, SECOND):
        wait_for_status(400, 1, address, new_key)

    compose(*operate, "revoke-key", team, new_key[:8])

    for address in (FIRST, SECOND):
        wait_for_status(401, 1, address, new_key)
