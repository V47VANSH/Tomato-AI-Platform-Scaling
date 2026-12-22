from types import SimpleNamespace

from fastapi import Request
from tomato_common.web import describe_route


def test_the_pattern_is_named_and_not_the_address() -> None:
    route = SimpleNamespace(path="/teams/{team_id}")
    request = Request({"type": "http", "method": "GET", "path": "/teams/7", "headers": [], "route": route})

    assert describe_route(request) == "GET /teams/{team_id}"


def test_an_address_without_a_route_is_not_repeated() -> None:
    request = Request({"type": "http", "method": "GET", "path": "/what-a-caller-typed", "headers": []})

    assert describe_route(request) == "unknown address"
