"""Refunds that agents have made, or that wait for a person."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.refunds import RefundRules


class Refund(BaseModel):
    id: UUID
    status: Literal["paid", "waiting", "refused"]
    amount_micro_inr: int
    order_number: str
    restaurant: str
    order_micro_inr: int  # the whole order
    items: list[str]
    customer: str
    problem: Literal["missing", "wrong", "cold", "damaged"]
    words: str  # of the customer, without personal data
    why: str  # the rule that has decided, or why a person has to
    agent_id: UUID
    agent: str
    session_id: UUID | None  # the conversation. None: it is older than what is kept
    decided_by: str | None  # None: the rules
    decided_at: datetime | None
    note: str
    created_at: datetime


LIST_REFUNDS = """
SELECT refunds.id, refunds.status, refunds.amount_micro_inr, orders.number AS order_number, orders.restaurant,
  (SELECT sum(price_micro_inr) FROM demo.order_items WHERE order_id = orders.id)::bigint AS order_micro_inr,
  ARRAY(SELECT name FROM demo.order_items WHERE refund_id = refunds.id ORDER BY id) AS items,
  customers.name AS customer, refunds.problem, refunds.words, refunds.why, refunds.agent_id, agents.title AS agent,
  refunds.session_id, control.name_of('person', refunds.decided_by) AS decided_by, refunds.decided_at, refunds.note,
  refunds.created_at
FROM demo.refunds
JOIN demo.orders ON orders.id = refunds.order_id
JOIN demo.customers ON customers.id = refunds.customer_id
JOIN control.agents ON agents.id = refunds.agent_id
WHERE refunds.team_id = :team_id AND refunds.id = coalesce(:refund_id, refunds.id)
ORDER BY refunds.status = 'waiting' DESC, refunds.created_at DESC LIMIT 200
"""
# Only the first of two people who decide at once changes anything.
DECIDE = """
UPDATE demo.refunds SET status = :status, note = :note, decided_by = :person_id, decided_at = now()
WHERE id = :refund_id AND team_id = :team_id AND status = 'waiting' RETURNING id
"""
READ_RULES = """
SELECT most_for_an_order_micro_inr, most_for_a_customer_micro_inr, most_for_an_agent_micro_inr, ceiling_micro_inr, days
FROM control.refund_rules WHERE team_id = :team_id
"""
SAVE_RULES = """
INSERT INTO control.refund_rules (
  team_id, most_for_an_order_micro_inr, most_for_a_customer_micro_inr, most_for_an_agent_micro_inr, ceiling_micro_inr,
  days
) VALUES (
  :team_id, :most_for_an_order_micro_inr, :most_for_a_customer_micro_inr, :most_for_an_agent_micro_inr,
  :ceiling_micro_inr, :days
)
ON CONFLICT (team_id) DO UPDATE SET most_for_an_order_micro_inr = excluded.most_for_an_order_micro_inr,
  most_for_a_customer_micro_inr = excluded.most_for_a_customer_micro_inr,
  most_for_an_agent_micro_inr = excluded.most_for_an_agent_micro_inr, ceiling_micro_inr = excluded.ceiling_micro_inr,
  days = excluded.days, changed_at = now()
"""
REMOVE_RULES = "DELETE FROM control.refund_rules WHERE team_id = :team_id"


async def list_refunds(connection: AsyncConnection, team_id: UUID, refund_id: UUID | None = None) -> list[Refund]:
    """First those that wait. refund_id: only this one."""
    rows = await connection.execute(text(LIST_REFUNDS), {"team_id": team_id, "refund_id": refund_id})
    return [Refund(**row) for row in rows.mappings()]


async def decide(
    connection: AsyncConnection, team_id: UUID, refund_id: UUID, person_id: UUID, *, is_approved: bool, note: str
) -> bool:
    """False: somebody was quicker."""
    values = {
        "team_id": team_id,
        "refund_id": refund_id,
        "person_id": person_id,
        "status": "paid" if is_approved else "refused",
        "note": note,
    }
    return (await connection.execute(text(DECIDE), values)).one_or_none() is not None


async def read_rules(connection: AsyncConnection, team_id: UUID) -> RefundRules | None:
    """None: this team serves no customers."""
    row = (await connection.execute(text(READ_RULES), {"team_id": team_id})).mappings().one_or_none()
    return None if row is None else RefundRules(**row)


async def save_rules(connection: AsyncConnection, team_id: UUID, rules: RefundRules) -> None:
    await connection.execute(text(SAVE_RULES), {"team_id": team_id, **rules.model_dump()})


async def remove_rules(connection: AsyncConnection, team_id: UUID) -> None:
    await connection.execute(text(REMOVE_RULES), {"team_id": team_id})
