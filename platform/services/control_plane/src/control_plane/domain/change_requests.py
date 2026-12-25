"""What somebody asks for, when nobody may do it alone (docs/decisions/0015-roles-and-permissions-v2.md)."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from control_plane.domain.budgets import Period
from control_plane.domain.provider_accounts import NewAccount, NewModel
from control_plane.domain.things import Kind, Receiver

Status = Literal["waiting", "approved", "refused", "withdrawn"]


class BiggerCap(BaseModel):
    """The cap of one period. It remembers the cap of the day, so that nobody approves a step they did not see."""

    kind: Literal["budget_cap"] = "budget_cap"
    period: Period
    from_micro_inr: int
    to_micro_inr: int

    @property
    def subject(self) -> str:
        """Only one request for the same subject can wait."""
        return self.period


class NewEndpoint(NewAccount):
    """A provider account, with those of its models that nobody has approved yet."""

    kind: Literal["endpoint"] = "endpoint"
    account_id: UUID
    name: str
    models: list[NewModel]

    @property
    def subject(self) -> str:
        return str(self.account_id)


class MoreAccess(BaseModel):
    """That somebody may use a thing. The names are for people, and stay as they were when somebody asked."""

    kind: Literal["access"] = "access"
    thing_id: UUID
    thing_kind: Kind
    thing: str
    to_kind: Receiver
    to_id: UUID
    to_name: str
    days: int | None  # None: for good

    @property
    def subject(self) -> str:
        return f"{self.thing_id} for {self.to_kind} {self.to_id}"


# Which of them it is can be seen in the field "kind".
Proposal = Annotated[BiggerCap | NewEndpoint | MoreAccess, Field(discriminator="kind")]
