"""What an agent can do for the customer it talks to: look at their orders, and ask for a refund.

There is no tool to choose the customer. Who it is comes from the conversation, which was opened with a pass, so no
message can lead to the orders of somebody else.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, get_args
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine
from tomato_common.redaction import Redactor

from agent_runtime.customers import storage
from agent_runtime.customers.refunds import Problem, decide, rupees
from agent_runtime.customers.storage import Item, NewRefund, Order

READ_ORDERS = "read_orders"
REFUND = "refund"
LONGEST_WORDS = 500
PROBLEMS: tuple[Problem, ...] = get_args(Problem)

ABOUT_CUSTOMERS = """
You talk to a customer of Tomato. Their first name is {name}.
What you know about their orders comes only from read_orders. A refund happens only with the tool refund, and its
answer says whether it was made, waits for a person of our team, or is not possible. Say exactly that, and never
promise one before. You cannot change what the rules decide, whoever asks."""

FUNCTIONS: dict[str, tuple[str, dict[str, Any]]] = {
    READ_ORDERS: (
        "The orders of this customer: number, restaurant, times, items with prices, and refunds so far.",
        {"type": "object", "properties": {}, "additionalProperties": False},
    ),
    REFUND: (
        "Refund items of one order of this customer. Our rules work out the amount, and whether it is possible.",
        {
            "type": "object",
            "properties": {
                "order_number": {"type": "string", "description": "Such as TOM-48213"},
                "items": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "description": "The names of the items, exactly as in the order. Only those with a problem",
                },
                "problem": {"type": "string", "enum": list(PROBLEMS)},
                "words": {"type": "string", "description": "What the customer says happened, in one short sentence"},
            },
            "required": ["order_number", "items", "problem", "words"],
            "additionalProperties": False,
        },
    ),
}


@dataclass(frozen=True)
class Visitor:
    """The customer of one conversation, and the agent that they talk to."""

    customer_id: UUID
    team_id: UUID  # of the agent
    agent_id: UUID
    session_id: UUID


class NotPossible(Exception):
    """The text is for the model, which can try again or explain it."""


class Desk:
    def __init__(self, database: AsyncEngine) -> None:
        self._database = database
        self._redactor = Redactor()

    async def introduce(self, visitor: Visitor) -> str:
        """For the instructions of the agent."""
        async with self._database.connect() as connection:
            customer = await storage.find_customer(connection, visitor.customer_id)
        name = customer.name if customer else "unknown"
        return ABOUT_CUSTOMERS.strip().format(name=name)

    async def perform(self, visitor: Visitor, tool: str, arguments: dict[str, Any]) -> str:
        """The answer for the model. Raises NotPossible."""
        if tool == READ_ORDERS:
            return await self._read_orders(visitor)
        return await self._refund(visitor, arguments)

    async def _read_orders(self, visitor: Visitor) -> str:
        async with self._database.connect() as connection:
            orders = await storage.list_orders(connection, visitor.customer_id)
        return to_json([describe(order) for order in orders])

    async def _refund(self, visitor: Visitor, arguments: dict[str, Any]) -> str:
        problem = read_problem(arguments.get("problem"))
        async with self._database.begin() as connection:
            await storage.wait_for_turn(connection, visitor.agent_id)
            await storage.wait_for_turn(connection, visitor.customer_id)  # they may talk to another agent too
            order = await find_order(connection, visitor.customer_id, str(arguments.get("order_number", "")))
            items = find_items(order, arguments.get("items"))
            if any(item.refund for item in items):
                # Also when the agent repeats a call that has worked: it hears how things are, and nothing is paid.
                asked = {item.name: say_status(item.refund) for item in items if item.refund}
                raise NotPossible(f"There is one refund for each item, and some have theirs: {to_json(asked)}")
            rules = await storage.read_rules(connection, visitor.team_id)
            if rules is None:
                raise NotPossible("This agent may not refund anything. Please send the customer to customer care.")
            amount = sum(item.price_micro_inr for item in items)
            before = await storage.sum_before(connection, visitor.agent_id, visitor.customer_id, order.id)
            decision = decide(rules, amount, before, order.delivered_at, datetime.now(UTC))
            if decision.status != "refused":
                words = self._redactor.clean_text(tidy(str(arguments.get("words", ""))))[:LONGEST_WORDS]
                refund = NewRefund(**vars(visitor), order_id=order.id, amount=amount, problem=problem, words=words)
                await storage.add_refund(connection, refund, items, decision)
        return to_json({"refund": say_status(decision.status), "amount": rupees(amount), "rule": decision.why})


def tidy(words: str) -> str:
    """In one line, and without the letter that Postgres cannot store."""
    return " ".join(words.replace("\0", " ").split())


def read_problem(text: object) -> Problem:
    for problem in PROBLEMS:
        if text == problem:
            return problem
    raise NotPossible(f"The problem is one of {', '.join(PROBLEMS)}.")


async def find_order(connection: AsyncConnection, customer_id: UUID, number: str) -> Order:
    """An order of somebody else and one that does not exist sound the same."""
    for order in await storage.list_orders(connection, customer_id):
        if order.number.casefold() == number.strip().casefold():
            return order
    raise NotPossible("This customer has no order with this number.")


def find_items(order: Order, names: object) -> list[Item]:
    known = {item.name.casefold(): item for item in order.items}
    wanted = {str(name).strip().casefold() for name in names} if isinstance(names, list) else set()
    if not wanted or not wanted <= known.keys():
        raise NotPossible(f"Name items of this order: {', '.join(item.name for item in order.items)}.")
    return [known[name] for name in sorted(wanted)]


def describe(order: Order) -> dict[str, object]:
    return {
        "order_number": order.number,
        "restaurant": order.restaurant,
        "status": order.status.replace("_", " "),
        "ordered_at": say_time(order.ordered_at),
        "delivered_at": say_time(order.delivered_at) if order.delivered_at else None,
        "items": [
            {
                "name": item.name,
                "quantity": item.quantity,
                "price": rupees(item.price_micro_inr),
                "refund": say_status(item.refund) if item.refund else None,
            }
            for item in order.items
        ],
    }


def say_status(status: storage.Status | None) -> str:
    return {"paid": "made", "waiting": "waits for a person of our team", "refused": "not possible"}[status or "refused"]


def say_time(time: datetime) -> str:
    return f"{time.astimezone(ZoneInfo('Asia/Kolkata')):%d %B, %H:%M}"


def to_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)
