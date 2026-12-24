"""What somebody asks for, when nobody may do it alone (docs/decisions/0015-roles-and-permissions-v1.md)."""

from typing import Literal

from pydantic import BaseModel

from control_plane.domain.budgets import Period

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
