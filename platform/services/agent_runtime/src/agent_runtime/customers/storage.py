"""What the agent runtime reads and writes about customers, their orders and refunds."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from agent_runtime.customers.refunds import Decision, Problem, RefundedBefore, Rules

KEEP_DAYS = 90  # as long as the conversations

Status = Literal["paid", "waiting", "refused"]


@dataclass(frozen=True)
class Item:
    id: UUID
    name: str
    quantity: int
    price_micro_inr: int  # for all of them together
    refund: Status | None  # None: nobody has asked for one


@dataclass(frozen=True)
class Order:
    id: UUID
    number: str
    restaurant: str
    status: Literal["on_the_way", "delivered", "cancelled"]
    ordered_at: datetime
    delivered_at: datetime | None
    items: list[Item]


@dataclass(frozen=True)
class Refund:
    id: UUID
    order_number: str
    items: list[str]
    amount_micro_inr: int
    status: Status
    why: str
    note: str  # of the person who has decided
    created_at: datetime
    decided_at: datetime | None


@dataclass(frozen=True)
class Customer:
    id: UUID
    name: str


FIND_CUSTOMER = "SELECT id, name FROM demo.customers WHERE id = :customer_id"
LIST_ORDERS = """
SELECT orders.id, orders.number, orders.restaurant, orders.status, orders.ordered_at, orders.delivered_at,
  items.id AS item_id, items.name, items.quantity, items.price_micro_inr, refunds.status AS refund
FROM demo.orders
JOIN demo.order_items AS items ON items.order_id = orders.id
LEFT JOIN demo.refunds ON refunds.id = items.refund_id
WHERE orders.customer_id = :customer_id
ORDER BY orders.ordered_at DESC, orders.id, items.id
"""
LIST_REFUNDS = """
SELECT refunds.id, orders.number AS order_number, refunds.amount_micro_inr, refunds.status, refunds.why, refunds.note,
  refunds.created_at, refunds.decided_at,
  ARRAY(SELECT name FROM demo.order_items WHERE refund_id = refunds.id ORDER BY id) AS items
FROM demo.refunds JOIN demo.orders ON orders.id = refunds.order_id
WHERE refunds.customer_id = :customer_id ORDER BY refunds.created_at
"""
READ_RULES = """
SELECT most_for_an_order_micro_inr, most_for_a_customer_micro_inr, most_for_an_agent_micro_inr, ceiling_micro_inr, days
FROM control.refund_rules WHERE team_id = :team_id
"""
# One after the other. Two refunds at once would both see the same sums from before.
ONE_AT_A_TIME = "SELECT pg_advisory_xact_lock(hashtextextended(cast(:whose AS text), 37))"
SUM_BEFORE = """
SELECT
  coalesce(sum(amount_micro_inr) FILTER (WHERE order_id = :order_id), 0)::bigint AS order_micro_inr,
  coalesce(sum(amount_micro_inr) FILTER (
    WHERE customer_id = :customer_id AND created_at > now() - interval '24 hours'
  ), 0)::bigint AS customer_micro_inr,
  coalesce(sum(amount_micro_inr) FILTER (
    WHERE agent_id = :agent_id AND created_at > now() - interval '24 hours'
  ), 0)::bigint AS agent_micro_inr
FROM demo.refunds WHERE status <> 'refused' AND (customer_id = :customer_id OR agent_id = :agent_id)
"""
ADD_REFUND = """
INSERT INTO demo.refunds (
  team_id, agent_id, session_id, customer_id, order_id, amount_micro_inr, problem, words, status, why, decided_at
) VALUES (
  :team_id, :agent_id, :session_id, :customer_id, :order_id, :amount, :problem, :words, :status, :why,
  CASE WHEN :status = 'paid' THEN now() END
) RETURNING id
"""
MARK_ITEMS = "UPDATE demo.order_items SET refund_id = :refund_id WHERE id = ANY (:items) AND refund_id IS NULL"

ADD_CUSTOMER = "INSERT INTO demo.customers (name, visitor) VALUES (:name, :visitor) RETURNING id"
ADD_ORDER = """
INSERT INTO demo.orders (customer_id, number, restaurant, status, ordered_at, delivered_at)
VALUES (:customer_id, :number, :restaurant, :status, :ordered_at, :delivered_at) RETURNING id
"""
ADD_ITEM = """
INSERT INTO demo.order_items (order_id, name, quantity, price_micro_inr) VALUES (:order_id, :name, :quantity, :price)
"""
COUNT_VISITS = """
SELECT count(*) FILTER (WHERE visitor = :visitor AND created_at > now() - interval '1 hour') AS of_visitor,
  count(*) AS of_all
FROM demo.customers WHERE created_at > now() - interval '24 hours'
"""
FORGET_OLD = "DELETE FROM demo.customers WHERE created_at < now() - make_interval(days => :keep_days)"


async def find_customer(connection: AsyncConnection, customer_id: UUID) -> Customer | None:
    row = (await connection.execute(text(FIND_CUSTOMER), {"customer_id": customer_id})).mappings().one_or_none()
    return None if row is None else Customer(**row)


async def list_orders(connection: AsyncConnection, customer_id: UUID) -> list[Order]:
    """The newest first. Never those of anybody else."""
    orders: dict[UUID, Order] = {}
    for row in (await connection.execute(text(LIST_ORDERS), {"customer_id": customer_id})).mappings():
        order = orders.setdefault(
            row["id"],
            Order(
                row["id"],
                row["number"],
                row["restaurant"],
                row["status"],
                row["ordered_at"],
                row["delivered_at"],
                items=[],
            ),
        )
        order.items.append(Item(row["item_id"], row["name"], row["quantity"], row["price_micro_inr"], row["refund"]))
    return list(orders.values())


async def list_refunds(connection: AsyncConnection, customer_id: UUID) -> list[Refund]:
    rows = await connection.execute(text(LIST_REFUNDS), {"customer_id": customer_id})
    return [Refund(**row) for row in rows.mappings()]


async def read_rules(connection: AsyncConnection, team_id: UUID) -> Rules | None:
    """None: this team refunds nothing."""
    row = (await connection.execute(text(READ_RULES), {"team_id": team_id})).mappings().one_or_none()
    return None if row is None else Rules(**row)


async def wait_for_turn(connection: AsyncConnection, whose: UUID) -> None:
    """Until the end of this transaction, nobody else gets a turn for the same agent or customer."""
    await connection.execute(text(ONE_AT_A_TIME), {"whose": str(whose)})


async def sum_before(connection: AsyncConnection, agent_id: UUID, customer_id: UUID, order_id: UUID) -> RefundedBefore:
    values = {"agent_id": agent_id, "customer_id": customer_id, "order_id": order_id}
    return RefundedBefore(**(await connection.execute(text(SUM_BEFORE), values)).mappings().one())


@dataclass(frozen=True)
class NewRefund:
    team_id: UUID
    agent_id: UUID
    session_id: UUID
    customer_id: UUID
    order_id: UUID
    amount: int
    problem: Problem
    words: str  # without personal data


async def add_refund(connection: AsyncConnection, refund: NewRefund, items: Sequence[Item], decision: Decision) -> None:
    refund_id = (await connection.execute(text(ADD_REFUND), {**vars(refund), **vars(decision)})).scalar_one()
    values = {"refund_id": refund_id, "items": [item.id for item in items]}
    marked = (await connection.execute(text(MARK_ITEMS), values)).rowcount
    if marked != len(items):  # cannot happen while everybody waits for their turn. If it does, nothing is paid
        raise RuntimeError("one of these items has a refund already")


async def add_customer(connection: AsyncConnection, name: str, visitor: str) -> UUID:
    customer_id: UUID = (await connection.execute(text(ADD_CUSTOMER), {"name": name, "visitor": visitor})).scalar_one()
    return customer_id


async def add_order(connection: AsyncConnection, customer_id: UUID, order: Order) -> None:
    values = {
        "customer_id": customer_id,
        "number": order.number,
        "restaurant": order.restaurant,
        "status": order.status,
        "ordered_at": order.ordered_at,
        "delivered_at": order.delivered_at,
    }
    order_id = (await connection.execute(text(ADD_ORDER), values)).scalar_one()
    for item in order.items:
        about = {"order_id": order_id, "name": item.name, "quantity": item.quantity, "price": item.price_micro_inr}
        await connection.execute(text(ADD_ITEM), about)


async def count_visits(connection: AsyncConnection, visitor: str) -> tuple[int, int]:
    """Of this visitor in the last hour, and of all in the last day."""
    row = (await connection.execute(text(COUNT_VISITS), {"visitor": visitor})).one()
    return row.of_visitor, row.of_all


async def forget_old(connection: AsyncConnection) -> None:
    await connection.execute(text(FORGET_OLD), {"keep_days": KEEP_DAYS})
