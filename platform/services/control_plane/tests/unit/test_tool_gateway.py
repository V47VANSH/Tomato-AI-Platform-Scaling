"""What we ask the gateway for tools, and what we do when its answer is of no use."""

import asyncio
import json
from collections.abc import Awaitable, Callable

import httpx2
import pytest
from control_plane.clients.tool_gateway import ToolGateway, connect_tool_gateway
from control_plane.domain.problems import Unavailable
from control_plane.repositories.tool_servers import SealedKeys

pytestmark = pytest.mark.unit

STEP = httpx2.Response(200, json={"address": "https://notes.example.com/sign-in", "sealed": "s"})


def use[Answer](
    reply: httpx2.Response, work: Callable[[ToolGateway], Awaitable[Answer]]
) -> tuple[Answer, httpx2.Request]:
    asked: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        asked.append(request)
        return reply

    async def begin() -> Answer:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(answer), base_url="http://tools") as http:
            return await work(ToolGateway(http, "our-token"))

    found = asyncio.run(begin())
    [request] = asked
    assert request.headers["Authorization"] == "Bearer our-token"
    return found, request


def test_only_locked_keys_are_sent() -> None:
    keys = SealedKeys(credential="locked-1", headers="locked-2", client="locked-3")
    reply = httpx2.Response(200, json={"problem": "It is away.", "tools": []})
    look, request = use(reply, lambda gateway: gateway.look("https://x.example.com", keys, "locked-4"))
    assert (look.problem, request.url.path) == ("It is away.", "/internal/look")
    assert json.loads(request.content) == {
        "url": "https://x.example.com",
        "credential_sealed": "locked-1",
        "headers_sealed": "locked-2",
        "sign_in_sealed": "locked-4",
    }


@pytest.mark.parametrize(
    ("console", "document"),
    [
        ("https://ai.example.com", "https://ai.example.com/tools/about-us.json"),
        ("http://localhost:3000", ""),  # nobody else can read a page on this computer
    ],
)
def test_somebody_signs_in_and_comes_back_to_our_console(console: str, document: str) -> None:
    step, request = use(STEP, lambda gateway: gateway.begin_sign_in("https://x.example.com", "state", None, console))
    body = json.loads(request.content)
    assert step.address == "https://notes.example.com/sign-in"
    assert (body["return_to"], body["client_document"]) == (f"{console}/tools/signed-in", document)


def test_a_sign_in_is_finished_and_renewed() -> None:
    _, finished = use(STEP, lambda gateway: gateway.finish_sign_in("https://x.example.com", "begun", "code", "iss"))
    assert json.loads(finished.content) == {
        "url": "https://x.example.com",
        "begun": "begun",
        "code": "code",
        "issuer": "iss",
    }
    _, renewed = use(STEP, lambda gateway: gateway.renew_sign_in("https://x.example.com", "locked"))
    assert (renewed.url.path, json.loads(renewed.content)["sealed"]) == ("/internal/sign-in/renew", "locked")


@pytest.mark.parametrize("reply", [httpx2.Response(500), httpx2.Response(200, content=b"<html>")])
def test_a_useless_answer_is_told_in_plain_words(reply: httpx2.Response) -> None:
    with pytest.raises(Unavailable, match="try again in a minute"):
        use(reply, lambda gateway: gateway.renew_sign_in("https://x.example.com", "locked"))


def test_a_gateway_that_is_away_is_told_in_the_same_words() -> None:
    def fail(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("nobody is there", request=request)

    async def look() -> None:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(fail), base_url="http://tools") as http:
            await ToolGateway(http, "our-token").look("https://x.example.com", SealedKeys())

    with pytest.raises(Unavailable, match="try again in a minute"):
        asyncio.run(look())


def test_the_way_to_the_gateway_goes_around_every_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    """A question to the gateway has the keys of tool servers in it."""
    monkeypatch.setenv("HTTP_PROXY", "http://somebody-else:3128")
    assert not connect_tool_gateway("http://tools").trust_env
