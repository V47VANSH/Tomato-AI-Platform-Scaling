"""How our own services ask the gateways: as every other caller does, and with patience if they are busy."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from uuid import UUID

import httpx2


class Refused(Exception):
    """The gateway says no, or is not there. The text is for people."""


async def post_patiently(
    http: httpx2.AsyncClient,
    path: str,
    body: Mapping[str, object],
    make_headers: Callable[[], Awaitable[dict[str, str]]],
    *,
    most_tries: int,
    longest_wait_seconds: int,
) -> httpx2.Response:
    """Asks again only if the gateway has refused the request before it did anything.

    make_headers: called before each try, because a pass may have ended while we waited.
    """
    for attempt in range(1, most_tries + 1):
        headers = await make_headers()
        try:
            answer = await http.post(path, json=body, headers=headers)
        except httpx2.ConnectError as error:
            if attempt == most_tries:
                raise Refused("The gateway cannot be reached at the moment.") from error
            await asyncio.sleep(attempt)
            continue
        except httpx2.HTTPError as error:
            raise Refused("The connection to the gateway broke. The last step may have happened or not.") from error
        wait = read_wait(answer, longest_wait_seconds)
        if wait is None or attempt == most_tries:
            return answer
        await asyncio.sleep(wait)
    raise AssertionError("the loop always returns or raises")


def read_wait(answer: httpx2.Response, longest_seconds: int) -> int | None:
    """None: waiting does not help, or takes too long."""
    if answer.status_code not in (httpx2.codes.TOO_MANY_REQUESTS, httpx2.codes.SERVICE_UNAVAILABLE):
        return None
    after = answer.headers.get("Retry-After", "")
    return int(after) if after.isdigit() and int(after) <= longest_seconds else None


def read_problem(answer: httpx2.Response) -> str:
    try:
        return str(answer.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return f"The gateway answered with status {answer.status_code}."


def read_id(content: str | None) -> UUID | None:
    try:
        return UUID(content or "")
    except ValueError:
        return None
