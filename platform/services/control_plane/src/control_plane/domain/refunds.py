"""What the agents of a team may refund to Tomato's customers. The agent runtime applies it (docs/decisions/0067)."""

from typing import Annotated, Self

from pydantic import BaseModel, Field, model_validator

MOST = 10**13  # one crore rupees, in millionths

Amount = Annotated[int, Field(ge=0, le=MOST)]


class RefundRules(BaseModel):
    """Up to these sums the rules decide alone. Above any of them, a person of the team does."""

    most_for_an_order_micro_inr: Amount
    most_for_a_customer_micro_inr: Amount  # in 24 hours
    most_for_an_agent_micro_inr: Amount  # in 24 hours
    ceiling_micro_inr: Amount  # for one order. Nobody can approve more
    days: Annotated[int, Field(ge=1, le=60)]  # after the delivery

    @model_validator(mode="after")
    def has_a_higher_ceiling(self) -> Self:
        if self.ceiling_micro_inr < self.most_for_an_order_micro_inr:
            raise ValueError("The most that can be approved is not less than what needs no person.")
        return self
