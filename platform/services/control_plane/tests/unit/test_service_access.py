"""Which service is calling, and may it?"""

import pytest
from control_plane.api.service_access import ServiceAccess
from fastapi import HTTPException

ACCESS = ServiceAccess({"gateway": "token-of-the-gateway", "agent-runtime": "token-of-the-agents"})


@pytest.mark.parametrize("header", ["Bearer token-of-the-gateway", "bearer token-of-the-gateway"])
def test_the_right_service_comes_in(header: str) -> None:
    ACCESS.only("gateway")(header)


def test_an_address_can_be_for_several_services() -> None:
    check = ACCESS.only("gateway", "agent-runtime")

    check("Bearer token-of-the-gateway")
    check("Bearer token-of-the-agents")


@pytest.mark.parametrize(
    "header",
    [
        "",
        "Bearer",
        "Bearer ",
        "token-of-the-gateway",
        "Basic token-of-the-gateway",
        "Token token-of-the-gateway",
        "Bearer token-of-the-gatewa",
        "Bearer token-of-the-gateway2",
        "Bearer Token-of-the-gateway",
        "Bearer tökén",
    ],
)
def test_an_unknown_caller_is_refused(header: str) -> None:
    with pytest.raises(HTTPException) as refusal:
        ACCESS.only("gateway")(header)
    assert (refusal.value.status_code, refusal.value.detail) == (401, "Unknown service")


def test_a_service_cannot_use_an_address_of_another() -> None:
    with pytest.raises(HTTPException) as refusal:
        ACCESS.only("gateway")("Bearer token-of-the-agents")
    assert (refusal.value.status_code, refusal.value.detail) == (403, "agent-runtime may not use this address")
