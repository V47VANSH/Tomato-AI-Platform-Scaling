"""What somebody asks for, when nobody may do it alone (docs/decisions/0015-roles-and-permissions-v2.md)."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from control_plane.domain.budgets import Period
from control_plane.domain.custom_models import CustomModel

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


class NewEndpoint(CustomModel):
    """A custom model that every team shall be able to use."""

    kind: Literal["endpoint"] = "endpoint"
    provider_id: UUID

    @property
    def subject(self) -> str:
        return str(self.provider_id)


# Which of them it is can be seen in the field "kind".
Proposal = Annotated[BiggerCap | NewEndpoint, Field(discriminator="kind")]
