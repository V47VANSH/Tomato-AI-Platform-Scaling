"""Sums over the two summaries. The rows of single requests are never read here, so a month is as quick as a day."""

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.usage_report import Spend, Traffic
from control_plane.repositories.reports import LATENCY_COUNTS

# The ledger has no foreign keys, so a payment of an unknown team is shown and not left out.
SPEND = """
SELECT usage.team_id, coalesce(teams.name, usage.team_id::text) AS team, sum(requests)::bigint AS requests,
  sum(input_tokens + output_tokens)::bigint AS tokens, sum(cost_micro_inr)::bigint AS micro_inr
FROM billing.usage_hour AS usage
LEFT JOIN control.teams ON teams.id = usage.team_id
WHERE hour >= :begin AND hour < :end
GROUP BY usage.team_id, teams.name
"""

# The second set, (), is one more row for all teams together. Its percentiles do not follow from those of the teams.
TRAFFIC = f"""
SELECT team_id, sum(requests)::bigint AS requests, sum(errors)::bigint AS errors, sum(fallbacks)::bigint AS fallbacks,
  telemetry.percentile({LATENCY_COUNTS}, 0.5) AS p50_ms,
  telemetry.percentile({LATENCY_COUNTS}, 0.95) AS p95_ms
FROM telemetry.traffic_hour
WHERE hour >= :begin AND hour < :end
GROUP BY GROUPING SETS ((team_id), ())
HAVING count(*) > 0
"""  # noqa: S608  every part is written in our files


async def read_spend(main: AsyncConnection, begin: datetime, end: datetime) -> list[Spend]:
    rows = await main.execute(text(SPEND), {"begin": begin, "end": end})
    return [Spend(**row) for row in rows.mappings()]


async def read_traffic(telemetry: AsyncConnection, begin: datetime, end: datetime) -> list[Traffic]:
    rows = await telemetry.execute(text(TRAFFIC), {"begin": begin, "end": end})
    return [Traffic(**row) for row in rows.mappings()]
