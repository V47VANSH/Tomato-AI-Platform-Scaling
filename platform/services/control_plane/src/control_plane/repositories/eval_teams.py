"""What only the test hook needs. Its teams are ordinary ones with the mark is_eval."""

from decimal import Decimal
from uuid import UUID

from pydantic_core import to_json
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.eval_team import Uses

# One use at a time, until the end of the transaction. Otherwise two could both be the last one allowed.
WAIT_FOR_TURN = "SELECT pg_advisory_xact_lock(hashtextextended('test hook', 0))"

# "<<=" means: is inside this network. The network of the caller is cut to its first bits by network().
COUNT_USES = """
SELECT
  count(*) FILTER (WHERE source_ip <<= network(:network) AND created_at > now() - interval '1 minute'),
  count(*) FILTER (WHERE source_ip <<= network(:network)),
  count(*)
FROM audit.audit_log
WHERE action = 'team.created_by_hook' AND created_at > now() - interval '1 day'
"""

ADD_BUDGET = """
INSERT INTO control.budgets (team_id, period, limit_micro_inr) VALUES (:team_id, 'total', :limit)
"""

ADD_GUARDRAILS = """
INSERT INTO control.guardrail_policies (team_id, blocked_topics) VALUES (:team_id, cast(:topics AS jsonb))
"""

# Nobody can switch it on for these teams later, because the hook has no such field.
SWITCH_CACHE_ON = "INSERT INTO control.cache_policies (team_id, enabled) VALUES (:team_id, true)"

# A few at a time, so that no caller waits long for tidying up. SKIP LOCKED leaves a team that somebody is changing.
DISABLE_OLD_TEAMS = """
UPDATE control.teams SET status = 'disabled'
WHERE id IN (
  SELECT id FROM control.teams
  WHERE is_eval AND status = 'active' AND created_at < now() - make_interval(days => :days)
  LIMIT 20
  FOR UPDATE SKIP LOCKED
)
RETURNING id
"""


async def count_uses(connection: AsyncConnection, network: str) -> Uses:
    await connection.execute(text(WAIT_FOR_TURN))
    row = (await connection.execute(text(COUNT_USES), {"network": network})).one()
    return Uses(*row)


async def add_policies(connection: AsyncConnection, team_id: UUID, budget_inr: Decimal, topics: list[str]) -> None:
    limit = int(budget_inr * 1_000_000)  # in micro-rupees. What is left of one is dropped
    await connection.execute(text(ADD_BUDGET), {"team_id": team_id, "limit": limit})
    await connection.execute(text(ADD_GUARDRAILS), {"team_id": team_id, "topics": to_json(topics).decode()})
    await connection.execute(text(SWITCH_CACHE_ON), {"team_id": team_id})


async def disable_old_teams(connection: AsyncConnection, days: int) -> list[UUID]:
    rows = await connection.execute(text(DISABLE_OLD_TEAMS), {"days": days})
    return list(rows.scalars())
