"""What a team may spend, up to the cap from the Platform team, and its guardrails."""

from control_plane.domain.budgets import Period
from control_plane.domain.guardrails import Guardrails
from control_plane.domain.problems import Conflict, Invalid, OverTheCap
from control_plane.repositories import policies as rows
from control_plane.repositories.policies import Budget
from control_plane.services.visit import Visit

MICRO = 1_000_000  # one rupee
NAMES = {"day": "a day", "month": "a month", "total": "all time"}


async def set_budget(visit: Visit, period: Period, micro_inr: int | None, tokens: int | None) -> None:
    if micro_inr is None and tokens is None:
        raise Invalid("A budget needs a limit in rupees or in tokens.")
    old = await rows.read_budget(visit.connection, visit.team_id, period)
    check_cap(old, micro_inr)
    await rows.set_limits(visit.connection, visit.team_id, period, micro_inr, tokens)
    after = {"limit_micro_inr": micro_inr, "limit_tokens": tokens}
    await visit.record("budget.changed", "budgets", period, before=describe(old), after=after)


async def remove_budget(visit: Visit, period: Period) -> None:
    """Then nothing limits this period any more."""
    old = await rows.read_budget(visit.connection, visit.team_id, period)
    if old.cap_micro_inr is not None:
        raise Conflict("The Platform team has set a cap here, so this budget can be lowered but not removed.")
    if old.limit_micro_inr is None and old.limit_tokens is None:
        return
    await rows.remove_budget(visit.connection, visit.team_id, period)
    await visit.record("budget.removed", "budgets", period, before=describe(old))


def check_cap(budget: Budget, micro_inr: int | None) -> None:
    cap = budget.cap_micro_inr
    if cap is not None and (micro_inr is None or micro_inr > cap):
        raise OverTheCap(
            f"The cap for {NAMES[budget.period]} is ₹{cap / MICRO:,.2f}. The Platform team can allow a bigger one."
        )


def describe(budget: Budget) -> dict[str, object]:
    return {"limit_micro_inr": budget.limit_micro_inr, "limit_tokens": budget.limit_tokens}


async def set_guardrails(visit: Visit, wish: Guardrails) -> None:
    old = await rows.read_guardrails(visit.connection, visit.team_id)
    topics: dict[str, str] = {}
    for topic in wish.blocked_topics:
        topics.setdefault(topic.casefold(), topic)  # "Politics" and "politics" are one topic for the gateway
    new = wish.model_copy(update={"blocked_topics": list(topics.values())})
    await rows.set_guardrails(visit.connection, visit.team_id, new)
    before, after = old.model_dump(), new.model_dump()
    await visit.record("guardrail.changed", "guardrail_policies", visit.team_id, before=before, after=after)
