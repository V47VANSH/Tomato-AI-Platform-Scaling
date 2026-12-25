"""What the gateway asks before a call of a tool that needs a person."""

import hashlib
import uuid
from typing import Any

from control_plane.domain.tool_rules import AskedCall

from .console import ConsoleForTests, Person


def ask_gateway(
    console: ConsoleForTests, team: uuid.UUID, *, number: int = 1, person: Person | None = None
) -> dict[str, Any]:
    """Another number stands for other values of the call."""
    call = AskedCall(
        team_id=team,
        fingerprint=hashlib.sha256(f"{team} {number} {person and person.id}".encode()).hexdigest(),
        tool_id=uuid.UUID(int=1),
        tool="shop/refund_order",
        effect="write",
        arguments=f'{{"amount":{number}}}',
        why="Refunds",
        person_id=person.id if person else None,
        application="shop-chat",
        request_id="req",
    )
    assert console.waiting_calls is not None and console.client.portal is not None
    return console.client.portal.call(console.waiting_calls.ask, call).model_dump(mode="json")
