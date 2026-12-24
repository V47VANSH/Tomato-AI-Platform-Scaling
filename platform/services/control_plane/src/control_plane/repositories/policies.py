"""What a team may spend, and its guardrails."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.budgets import Period
from control_plane.domain.guardrails import Guardrails


class Budget(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)  # "no value" is written as null

    period: Period
    limit_micro_inr: int | None = None  # None: no limit in rupees
    limit_tokens: int | None = None
    cap_micro_inr: int | None = None  # the most that the Platform team allows. None: no cap


class BudgetInUse(Budget):
    spent_micro_inr: int
    spent_tokens: int


# FOR UPDATE: whoever changes the same budget at the same moment waits, so nobody goes past a new cap.
READ_BUDGET = """
SELECT period, limit_micro_inr, limit_tokens, ceiling_micro_inr AS cap_micro_inr
FROM control.budgets WHERE team_id = :team_id AND period = :period
FOR UPDATE
"""

# From the ledger's summary. Days and months are those of India, as the gateway counts them.
LIST_BUDGETS = """
WITH begins (period, at) AS (
  VALUES ('day', date_trunc('day', now(), 'Asia/Kolkata')),
    ('month', date_trunc('month', now(), 'Asia/Kolkata')),
    ('total', '-infinity'::timestamptz)
)
SELECT begins.period, budgets.limit_micro_inr, budgets.limit_tokens, budgets.ceiling_micro_inr AS cap_micro_inr,
  coalesce(sum(usage.cost_micro_inr), 0)::bigint AS spent_micro_inr,
  coalesce(sum(usage.input_tokens + usage.output_tokens), 0)::bigint AS spent_tokens
FROM begins
LEFT JOIN control.budgets ON budgets.team_id = :team_id AND budgets.period = begins.period
LEFT JOIN billing.usage_hour AS usage ON usage.team_id = :team_id AND usage.hour >= begins.at
GROUP BY begins.period, begins.at, budgets.id
ORDER BY begins.at DESC
"""

SET_LIMITS = """
INSERT INTO control.budgets (team_id, period, limit_micro_inr, limit_tokens)
VALUES (:team_id, :period, :limit_micro_inr, :limit_tokens)
ON CONFLICT (team_id, period)
DO UPDATE SET limit_micro_inr = excluded.limit_micro_inr, limit_tokens = excluded.limit_tokens
"""

REMOVE_BUDGET = "DELETE FROM control.budgets WHERE team_id = :team_id AND period = :period"

READ_GUARDRAILS = """
SELECT pii_mode, blocked_topics, schema_repair FROM control.guardrail_policies WHERE team_id = :team_id
"""

SET_GUARDRAILS = """
INSERT INTO control.guardrail_policies (team_id, pii_mode, blocked_topics, schema_repair)
VALUES (:team_id, :pii_mode, to_jsonb(cast(:blocked_topics AS text[])), :schema_repair)
ON CONFLICT (team_id) DO UPDATE
SET pii_mode = excluded.pii_mode, blocked_topics = excluded.blocked_topics, schema_repair = excluded.schema_repair
"""


async def list_budgets(connection: AsyncConnection, team_id: UUID) -> list[BudgetInUse]:
    """Always three: for a day, a month, and ever."""
    rows = await connection.execute(text(LIST_BUDGETS), {"team_id": team_id})
    return [BudgetInUse(**row) for row in rows.mappings()]


async def read_budget(connection: AsyncConnection, team_id: UUID, period: Period) -> Budget:
    rows = await connection.execute(text(READ_BUDGET), {"team_id": team_id, "period": period})
    row = rows.mappings().one_or_none()
    return Budget(period=period) if row is None else Budget(**row)


async def set_limits(
    connection: AsyncConnection, team_id: UUID, period: Period, micro_inr: int | None, tokens: int | None
) -> None:
    values = {"team_id": team_id, "period": period, "limit_micro_inr": micro_inr, "limit_tokens": tokens}
    await connection.execute(text(SET_LIMITS), values)


async def remove_budget(connection: AsyncConnection, team_id: UUID, period: Period) -> None:
    await connection.execute(text(REMOVE_BUDGET), {"team_id": team_id, "period": period})


async def read_guardrails(connection: AsyncConnection, team_id: UUID) -> Guardrails:
    """A team that never changed them has the defaults."""
    row = (await connection.execute(text(READ_GUARDRAILS), {"team_id": team_id})).mappings().one_or_none()
    return Guardrails() if row is None else Guardrails(**row)


async def set_guardrails(connection: AsyncConnection, team_id: UUID, wish: Guardrails) -> None:
    await connection.execute(text(SET_GUARDRAILS), {"team_id": team_id, **wish.model_dump()})


# The cap, for the Platform team.

# A budget above its new cap comes down with it. A team without a budget gets one, because a cap needs a budget to hold.
SET_CAP = """
INSERT INTO control.budgets (team_id, period, limit_micro_inr, ceiling_micro_inr)
VALUES (:team_id, :period, :cap_micro_inr, :cap_micro_inr)
ON CONFLICT (team_id, period) DO UPDATE
SET limit_micro_inr = least(budgets.limit_micro_inr, excluded.ceiling_micro_inr),
  ceiling_micro_inr = excluded.ceiling_micro_inr
"""


async def set_cap(connection: AsyncConnection, team_id: UUID, period: Period, cap_micro_inr: int) -> None:
    values = {"team_id": team_id, "period": period, "cap_micro_inr": cap_micro_inr}
    await connection.execute(text(SET_CAP), values)
