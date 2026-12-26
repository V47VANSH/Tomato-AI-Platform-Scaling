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
    ("amount", "order", "customer", "agent", "status", "why"),
    [
        (180, 0, 0, 0, "paid", "Up to ₹500 for one order"),
        (500, 0, 0, 0, "paid", "Up to ₹500 for one order"),  # exactly the limit
        (501, 0, 0, 0, "waiting", "Above ₹500 for one order, a person"),
        (200, 301, 301, 301, "waiting", "Above ₹500 for one order, a person"),  # small ones, together too much
        (200, 0, 800, 800, "paid", "Up to ₹500 for one order"),
        (200, 0, 801, 801, "waiting", "Above ₹1,000 for one customer in 24 hours, a person"),
        (200, 0, 0, 19_800, "paid", "Up to ₹500 for one order"),
        (200, 0, 0, 19_801, "waiting", "There were many refunds today"),
        (5000, 0, 0, 0, "waiting", "Above ₹500 for one order, a person"),
        (5001, 0, 0, 0, "refused", "Above ₹5,000 for one order, only customer care"),  # nobody can approve this
        (200, 4801, 4801, 4801, "refused", "Above ₹5,000 for one order, only customer care"),
    ],
)
def test_how_much(amount: int, order: int, customer: int, agent: int, status: str, why: str) -> None:
    before = RefundedBefore(order * MICRO, customer * MICRO, agent * MICRO)
    decision = decide(RULES, amount * MICRO, before, NOW - timedelta(hours=1), NOW)
    assert decision.status == status
    assert decision.why.startswith(why)


@pytest.mark.parametrize(
    ("delivered_at", "status", "why"),
    [
        (NOW, "paid", "Up to"),
        (NOW - timedelta(days=2), "paid", "Up to"),
        (NOW - timedelta(days=2, seconds=1), "refused", "Refunds are possible for 2 days"),
        (None, "refused", "The order was not delivered"),
    ],
)
def test_when(delivered_at: datetime | None, status: str, why: str) -> None:
    decision = decide(RULES, MICRO, RefundedBefore(0, 0, 0), delivered_at, NOW)
    assert decision.status == status
    assert decision.why.startswith(why)


def test_amounts_in_words() -> None:
    sums = {180_000_000: "₹180", 12_500_000: "₹12.50", 5_000_000_000: "₹5,000", 1_234_010_000: "₹1,234.01", 0: "₹0"}
    assert {micro: rupees(micro) for micro in sums} == sums


def test_a_pass_opens_one_thing_for_five_minutes() -> None:
    seals = Conversations("ours")
    wish = CustomerPass(customer_id=UUID(int=1), agent_id=UUID(int=2), application="chat")
    secret, ends_at = make_pass(seals, wish, NOW)
    assert ends_at == NOW + timedelta(minutes=5)
    assert read_pass(seals, secret, NOW) == wish
    assert read_pass(seals, secret, ends_at - timedelta(seconds=1)) == wish
    for later in (timedelta(0), timedelta(seconds=1), timedelta(days=300)):
        assert read_pass(seals, secret, ends_at + later) is None
    assert read_pass(Conversations("another"), secret, NOW) is None
    changed = secret[:-3] + ("A" if secret[-3] != "A" else "B") + secret[-2:]
    for wrong in (changed, "", "tmc_", "tmc_%%%", secret + "%", secret.removeprefix("tmc_"), "tmt_something"):
        assert read_pass(seals, wrong, NOW) is None, wrong
