"""Asking the gateway again must never do something twice."""

import asyncio
from collections.abc import Callable

import httpx2
import pytest
from tomato_common.ask_gateway import Refused, post_patiently, read_id, read_problem

pytestmark = pytest.mark.unit

BUSY = httpx2.Response(429, headers={"Retry-After": "2"})
DONE = httpx2.Response(200, json={})


class Gateway:
    """It answers one step after another, and notes how long somebody has waited."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *steps: httpx2.Response | Callable[..., Exception]) -> None:
        self.steps = list(steps)
        self.waits: list[float] = []
        self.passes: list[str] = []

        async def sleep(seconds: float) -> None:
            self.waits.append(seconds)

        monkeypatch.setattr("tomato_common.ask_gateway.asyncio.sleep", sleep)

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        self.passes.append(request.headers["Authorization"])
        step = self.steps.pop(0)
        if isinstance(step, httpx2.Response):
            return step
        raise step("broken", request=request)

    def ask(self) -> httpx2.Response:
        async def make_headers() -> dict[str, str]:
            return {"Authorization": f"pass {len(self.passes) + 1}"}

        async def post() -> httpx2.Response:
            transport = httpx2.MockTransport(self.answer)
            async with httpx2.AsyncClient(transport=transport, base_url="http://gateway") as http:
                return await post_patiently(http, "/x", {}, make_headers, most_tries=3, longest_wait_seconds=10)

        return asyncio.run(post())


def test_it_waits_as_long_as_the_gateway_says(monkeypatch: pytest.MonkeyPatch) -> None:
    gateway = Gateway(monkeypatch, BUSY, httpx2.Response(503, headers={"Retry-After": "10"}), DONE)
    assert gateway.ask().status_code == 200
    assert gateway.waits == [2, 10]
    assert gateway.passes == ["pass 1", "pass 2", "pass 3"]  # a pass can end while we wait


@pytest.mark.parametrize(
    "answer",
    [
        httpx2.Response(429),  # nobody said how long
        httpx2.Response(429, headers={"Retry-After": "11"}),
        httpx2.Response(429, headers={"Retry-After": "soon"}),
        httpx2.Response(500, headers={"Retry-After": "1"}),  # it may have done something
        httpx2.Response(403),
    ],
)
def test_it_does_not_ask_again_when_that_cannot_help(answer: httpx2.Response, monkeypatch: pytest.MonkeyPatch) -> None:
    gateway = Gateway(monkeypatch, answer)
    assert gateway.ask() is answer
    assert gateway.waits == []


def test_it_gives_up_after_the_last_try(monkeypatch: pytest.MonkeyPatch) -> None:
    gateway = Gateway(monkeypatch, BUSY, BUSY, BUSY)
    assert gateway.ask().status_code == 429
    assert len(gateway.waits) == 2


def test_nobody_was_there_so_it_asks_again(monkeypatch: pytest.MonkeyPatch) -> None:
    gateway = Gateway(monkeypatch, httpx2.ConnectError, DONE)
    assert gateway.ask().status_code == 200
    gateway = Gateway(monkeypatch, *[httpx2.ConnectError] * 3)
    with pytest.raises(Refused, match="cannot be reached"):
        gateway.ask()
    assert gateway.waits == [1, 2]


@pytest.mark.parametrize("error", [httpx2.ReadTimeout, httpx2.ReadError])
def test_a_broken_connection_is_not_tried_again(error: type[httpx2.HTTPError], monkeypatch: pytest.MonkeyPatch) -> None:
    """The gateway may have paid out a refund already, and only its answer was lost."""
    gateway = Gateway(monkeypatch, error, DONE)
    with pytest.raises(Refused, match="may have happened"):
        gateway.ask()
    assert len(gateway.passes) == 1


@pytest.mark.parametrize("body", [b"<html>", b"[]", b"{}", b'{"error": "text"}', b'{"error": null}'])
def test_an_unknown_error_says_its_status(body: bytes) -> None:
    assert read_problem(httpx2.Response(502, content=body)) == "The gateway answered with status 502."


def test_a_problem_and_an_id_are_read() -> None:
    assert read_problem(httpx2.Response(403, json={"error": {"message": "Not for you."}})) == "Not for you."
    text = "01900000-0000-7000-8000-0000003f9a2c"
    assert str(read_id(text)) == text
    assert (read_id(None), read_id(""), read_id("7")) == (None, None, None)
