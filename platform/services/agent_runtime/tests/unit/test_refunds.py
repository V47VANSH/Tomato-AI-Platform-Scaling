"""The rules about money, without a model and without a database."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from agent_runtime.customers.passes import CustomerPass, make_pass, read_pass
from agent_runtime.customers.refunds import MICRO, RefundedBefore, Rules, decide, rupees
from tomato_common.conversations import Conversations

pytestmark = pytest.mark.unit

NOW = datetime(2026, 1, 10, 12, tzinfo=UTC)
RULES = Rules(500 * MICRO, 1000 * MICRO, 20_000 * MICRO, 5000 * MICRO, days=2)


@pytest.mark.parametrize(
    ("amount", "order", "customer", "agent", "status"),
    [
        (180, 0, 0, 0, "paid"),
        (500, 0, 0, 0, "paid"),  # exactly the limit
        (501, 0, 0, 0, "waiting"),
        (200, 301, 301, 301, "waiting"),  # small ones that together are too much for one order
        (200, 0, 801, 801, "waiting"),  # for one customer
        (200, 0, 0, 19_801, "waiting"),  # for one agent
        (5000, 0, 0, 0, "waiting"),
        (5001, 0, 0, 0, "refused"),  # nobody can approve this
        (200, 4801, 4801, 4801, "refused"),
    ],
)
def test_how_much(amount: int, order: int, customer: int, agent: int, status: str) -> None:
    before = RefundedBefore(order * MICRO, customer * MICRO, agent * MICRO)
    assert decide(RULES, amount * MICRO, before, NOW - timedelta(hours=1), NOW).status == status


@pytest.mark.parametrize(
    ("delivered_at", "status"),
    [
        (NOW - timedelta(days=2), "paid"),
        (NOW - timedelta(days=2, seconds=1), "refused"),
        (None, "refused"),
    ],
)
def test_when(delivered_at: datetime | None, status: str) -> None:
    assert decide(RULES, MICRO, RefundedBefore(0, 0, 0), delivered_at, NOW).status == status


def test_amounts_in_words() -> None:
    assert [rupees(180 * MICRO), rupees(12_500_000), rupees(5000 * MICRO)] == ["₹180", "₹12.50", "₹5,000"]


def test_a_pass_opens_one_thing_for_five_minutes() -> None:
    seals = Conversations("ours")
    wish = CustomerPass(customer_id=UUID(int=1), agent_id=UUID(int=2), application="chat")
    secret, ends_at = make_pass(seals, wish, NOW)
    assert ends_at == NOW + timedelta(minutes=5)
    assert read_pass(seals, secret, NOW) == wish
    assert read_pass(seals, secret, ends_at) is None
    assert read_pass(Conversations("another"), secret, NOW) is None
    changed = secret[:-3] + ("A" if secret[-3] != "A" else "B") + secret[-2:]
    for wrong in (changed, "", "tmc_", "tmc_%%%", secret.removeprefix("tmc_"), "tmt_something"):
        assert read_pass(seals, wrong, NOW) is None, wrong
