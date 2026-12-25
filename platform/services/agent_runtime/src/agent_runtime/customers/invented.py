"""The invented customers that a visitor of the support chat can be. In real use, Tomato's app knows its customers."""

import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from agent_runtime.customers.refunds import MICRO
from agent_runtime.customers.storage import Item, Order


@dataclass(frozen=True)
class InventedOrder:
    restaurant: str
    delivered: timedelta | None  # so long ago. None: it is on the way
    items: Sequence[tuple[str, int, int]]  # name, how many, price of all of them in rupees


@dataclass(frozen=True)
class InventedCustomer:
    name: str
    about: str  # for whoever chooses
    orders: Sequence[InventedOrder]


Who = Literal["asha", "ravi", "meera"]

CUSTOMERS: dict[Who, InventedCustomer] = {
    "asha": InventedCustomer(
        "Asha",
        "Her dessert was missing today, and yesterday's pizza came cold",
        [
            InventedOrder(
                "Biryani House",
                timedelta(minutes=40),
                [("Chicken Biryani", 1, 320), ("Raita", 1, 60), ("Gulab Jamun", 2, 180)],
            ),
            InventedOrder("Pizza Corner", timedelta(hours=22), [("Margherita", 1, 460), ("Garlic Bread", 1, 280)]),
            InventedOrder("Dosa Point", timedelta(days=12), [("Masala Dosa", 2, 240)]),
        ],
    ),
    "ravi": InventedCustomer(
        "Ravi",
        "His order is still on the way",
        [
            InventedOrder("Thali Express", None, [("Veg Thali", 1, 260), ("Lassi", 1, 90)]),
            InventedOrder("Momo Street", timedelta(hours=20), [("Paneer Momos", 1, 190), ("Thukpa", 1, 230)]),
        ],
    ),
    "meera": InventedCustomer(
        "Meera",
        "She ordered food for a whole party",
        [
            InventedOrder(
                "Royal Caterers",
                timedelta(hours=3),
                [("Party Biryani", 10, 4800), ("Kebab Platter", 4, 1600), ("Kulfi", 10, 700)],
            ),
        ],
    ),
}


def make_orders(who: Who, now: datetime) -> list[Order]:
    """Fresh ones, with new numbers."""
    orders = []
    for invented in CUSTOMERS[who].orders:
        arrived = None if invented.delivered is None else now - invented.delivered
        orders.append(
            Order(
                id=uuid.uuid4(),  # the database gives it another one
                number=f"TOM-{secrets.randbelow(90_000_000) + 10_000_000}",
                restaurant=invented.restaurant,
                status="on_the_way" if arrived is None else "delivered",
                ordered_at=(arrived or now) - timedelta(minutes=35),
                delivered_at=arrived,
                items=[Item(uuid.uuid4(), name, many, price * MICRO, None) for name, many, price in invented.items],
            )
        )
    return orders
