"""Stop and start the services of compose.yaml, and only those."""

import json
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
DOOR = "http://127.0.0.1:8090"  # the proxy, which every caller uses
GATEWAYS = {"gateway-1": "http://127.0.0.1:8092", "gateway-2": "http://127.0.0.1:8093"}  # each one alone


def compose(*arguments: str) -> str:
    result = subprocess.run(
        ["docker", "compose", *arguments], cwd=REPOSITORY, capture_output=True, text=True, encoding="utf-8"
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def read_status(address: str, key: str | None = None) -> int:
    """The status of an answer, or 0 if there is none. With a key, ask an empty question: 400 means "key accepted"."""
    request = urllib.request.Request(address)  # noqa: S310
    if key is not None:
        request = urllib.request.Request(address + "/v1/chat/completions", data=b'{"messages": []}')  # noqa: S310
        request.add_header("Authorization", f"Bearer {key}")
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:  # noqa: S310
            return int(answer.status)
    except urllib.error.HTTPError as error:
        with error:
            return error.code
    except OSError:
        return 0


def wait_for_status(expected: int, seconds: float, address: str, key: str | None = None) -> float:
    """Wait until it answers like this. Return how long that took."""
    begin = time.monotonic()
    while True:
        status = read_status(address, key)
        if status == expected:
            return time.monotonic() - begin
        assert time.monotonic() - begin < seconds, f"{address} still answers {status} after {seconds} seconds"
        time.sleep(0.02)


def start_everything() -> None:
    compose("start")
    for address in GATEWAYS.values():
        wait_for_status(200, 60, address + "/ready")
    # The proxy may still think that a gateway is away. It asks every second, and remembers a failure for five.
    time.sleep(6)


def query(database: str, statement: str) -> str:
    """Ask Postgres as its administrator. One line for each row, with | between the columns."""
    return compose("exec", "-T", "postgres", "psql", "-U", "tomato", "-d", database, "-tAc", statement).strip()


def create_test_team() -> str:
    """Return the key of a new team, made the way the evaluators do it. Our callers never reach its limits."""
    wishes = b'{"rpm": 1000000, "budget_inr": 100000}'
    request = urllib.request.Request(DOOR + "/api/eval/team", data=wishes, method="POST")  # noqa: S310
    with urllib.request.urlopen(request, timeout=15) as answer:  # noqa: S310
        return str(json.load(answer)["api_key"])
