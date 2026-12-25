"""May this be refunded, and by whom? These rules decide, and not the model (docs/decisions/0067).

A model can be talked into anything. So it only says which items of which order, and what was wrong with them. What they
cost, what was refunded before, and what that means is worked out here.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

MICRO = 1_000_000  # money is kept in millionths of a rupee

Problem = Literal["missing", "wrong", "cold", "damaged"]


@dataclass(frozen=True)
class Rules:
    """Up to these sums the rules decide alone. Above any of them, a person does."""

    most_for_an_order_micro_inr: int
    most_for_a_customer_micro_inr: int  # in 24 hours
    most_for_an_agent_micro_inr: int  # in 24 hours
    ceiling_micro_inr: int  # for one order. Nobody can approve more
    days: int  # after the delivery


@dataclass(frozen=True)
class RefundedBefore:
    """What was paid already, and what still waits for a person."""

    order_micro_inr: int
    customer_micro_inr: int  # in the last 24 hours
    agent_micro_inr: int  # in the last 24 hours


@dataclass(frozen=True)
class Decision:
    status: Literal["paid", "waiting", "refused"]
    why: str  # for the customer, and for whoever decides


def decide(rules: Rules, amount: int, before: RefundedBefore, delivered_at: datetime | None, now: datetime) -> Decision:
    if delivered_at is None:
        return Decision("refused", "The order was not delivered, so there is nothing to refund here.")
    if now - delivered_at > timedelta(days=rules.days):
        return Decision("refused", f"Refunds are possible for {rules.days} days after the delivery. That time is over.")
    if before.order_micro_inr + amount > rules.ceiling_micro_inr:
        limit = rupees(rules.ceiling_micro_inr)
        return Decision("refused", f"Above {limit} for one order, only customer care can help. Please call them.")
    if before.order_micro_inr + amount > rules.most_for_an_order_micro_inr:
        limit = rupees(rules.most_for_an_order_micro_inr)
        return Decision("waiting", f"Above {limit} for one order, a person of our team decides.")
    if before.customer_micro_inr + amount > rules.most_for_a_customer_micro_inr:
        limit = rupees(rules.most_for_a_customer_micro_inr)
        return Decision("waiting", f"Above {limit} for one customer in 24 hours, a person of our team decides.")
    if before.agent_micro_inr + amount > rules.most_for_an_agent_micro_inr:  # how much that is, customers need not know
        return Decision("waiting", "There were many refunds today, so a person of our team looks at this one.")
    return Decision("paid", f"Up to {rupees(rules.most_for_an_order_micro_inr)} for one order is refunded at once.")


def rupees(micro: int) -> str:
    """₹180, or ₹12.50"""
    whole, rest = divmod(micro, MICRO)
    return f"₹{whole:,}" if rest == 0 else f"₹{micro / MICRO:,.2f}"
