"""Rules about single calls of tools: which wait for a person, and which never happen (docs/decisions/0056)."""

import re
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from control_plane.domain.tools import Effect

Outcome = Literal["ask", "refuse"]
Comparison = Literal["over", "under", "equal", "other"]
CallStatus = Literal["waiting", "approved", "refused", "used"]

# "orders-shop/cancel_order", or "orders-shop/*" for all tools of a server.
ToolPattern = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*/(\*|[A-Za-z0-9_.-]{1,128})$")]
# "amount", or "body.amount" inside of another.
ARGUMENT = re.compile(r"[A-Za-z0-9_-]{1,100}(\.[A-Za-z0-9_-]{1,100}){0,5}")


class ArgumentCondition(BaseModel):
    """A demand on one value of a call. If the call has no such value, the rule applies all the same."""

    model_config = ConfigDict(extra="forbid")

    name: str
    # Not "is": that is a word of Python.
    comparison: Comparison = Field(alias="is")
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]

    @model_validator(mode="after")
    def makes_sense(self) -> Self:
        if not ARGUMENT.fullmatch(self.name):
            raise ValueError("Please write the name of a value as the tool has it, such as amount or body.amount.")
        if self.comparison in ("over", "under") and not is_number(self.value):
            raise ValueError(f"{self.value} is no number, so nothing can be more or less than that.")
        return self


def is_number(text: str) -> bool:
    try:
        return Decimal(text).is_finite()
    except InvalidOperation:
        return False


class AskedCall(BaseModel):
    """A call that needs a person, as the gateway tells it."""

    team_id: UUID
    fingerprint: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    tool_id: UUID
    tool: str
    effect: Effect
    arguments: str
    why: str
    person_id: UUID | None
    application: str
    request_id: str


class CallAnswer(BaseModel):
    """status "approved": it may go now, once."""

    id: UUID
    status: CallStatus
    reason: str = ""
