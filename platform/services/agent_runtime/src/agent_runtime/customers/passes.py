"""The pass of a customer: for five minutes it opens one conversation with one agent, and nothing else.

We make it and only we read it, so it is simply sealed. No other door of the platform knows such a pass.
"""

import base64
import binascii
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from tomato_common.conversations import Conversations

START = "tmc_"  # so that people, our logs and secret scanners recognise it
LASTS = timedelta(minutes=5)
USE = "customer pass"  # sealed together with it, so that no other sealed text of ours works as a pass


@dataclass(frozen=True)
class CustomerPass:
    customer_id: UUID
    agent_id: UUID
    application: str  # the program that has asked for it


def make_pass(seals: Conversations, wish: CustomerPass, now: datetime) -> tuple[str, datetime]:
    """The pass, and when it ends."""
    ends_at = now + LASTS
    content = {name: str(value) for name, value in vars(wish).items()} | {"ends_at": ends_at.timestamp()}
    return START + base64.urlsafe_b64encode(seals.seal(json.dumps(content), USE)).decode(), ends_at


def read_pass(seals: Conversations, secret: str, now: datetime) -> CustomerPass | None:
    """None: it is not ours, or it is over."""
    if not secret.startswith(START):
        return None
    try:
        sealed = base64.b64decode(secret.removeprefix(START), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError):
        return None
    opened = seals.open(sealed, USE)
    if opened is None:
        return None
    content = json.loads(opened)
    if datetime.fromtimestamp(content["ends_at"], UTC) <= now:
        return None
    return CustomerPass(UUID(content["customer_id"]), UUID(content["agent_id"]), content["application"])
