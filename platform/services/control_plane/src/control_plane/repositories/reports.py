"""Sums for the Overview page, each worked out in one pass: for each step, each team, each model, and all together.

Only summaries are read here and never single requests, except for the money of the last hour.
"""

from collections.abc import Iterable
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.reports import Sums, Traffic, Use, Window

# Adds up the lists of counts place by place. There is a telemetry.sum_counts for that, but it calls a function for each
# row: for the rows of a month this took 28 ms and that one 655.
RANGES = 27  # the limits of telemetry.latency_limits(), and one range without an end
LATENCY_COUNTS = f"ARRAY[{', '.join(f'sum(latency_counts[{place}])' for place in range(1, RANGES + 1))}]::bigint[]"

# In each row, one of at, team_id and model is filled. In the last one none is: it is for all together.
IN_FOUR_WAYS = "GROUP BY GROUPING SETS ((at), (team_id), (model), ())"

# The last hour comes from the summary by minute, everything longer from the one by hour.
TRAFFIC = f"""
SELECT at, team_id, model, sum(requests)::bigint AS requests, sum(errors)::bigint AS errors,
  sum(cache_hits)::bigint AS cache_hits, sum(fallbacks)::bigint AS fallbacks,
  telemetry.percentile({LATENCY_COUNTS}, 0.5) AS p50_ms,
  telemetry.percentile({LATENCY_COUNTS}, 0.95) AS p95_ms,
  telemetry.percentile({LATENCY_COUNTS}, 0.99) AS p99_ms
FROM (
  SELECT date_bin(:step, {{time}}, :begin) AS at, team_id, served_model AS model, requests, errors, cache_hits,
    fallbacks, latency_counts
  FROM {{table}}
  WHERE {{time}} >= :begin AND {{time}} < :end AND team_id = ANY(:teams)
) AS rows
{IN_FOUR_WAYS}
HAVING count(*) > 0
"""  # noqa: S608  every part is written in this file
TRAFFIC_BY_MINUTE = TRAFFIC.format(table="telemetry.traffic_minute", time="minute")
TRAFFIC_BY_HOUR = TRAFFIC.format(table="telemetry.traffic_hour", time="hour")

USE = f"""
SELECT at, team_id, model, sum(input_tokens + output_tokens)::bigint AS tokens,
  sum(cost_micro_inr)::bigint AS spent_micro_inr
FROM (
  SELECT date_bin(:step, {{time}}, :begin) AS at, usage.team_id, coalesce(models.alias, usage.model_id::text) AS model,
    input_tokens, output_tokens, cost_micro_inr
  FROM {{table}} AS usage LEFT JOIN control.models ON models.id = usage.model_id
  WHERE {{time}} >= :begin AND {{time}} < :end AND usage.team_id = ANY(:teams)
) AS rows
{IN_FOUR_WAYS}
HAVING count(*) > 0
"""  # noqa: S608
USE_BY_REQUEST = USE.format(table="billing.usage_ledger", time="occurred_at")
USE_BY_HOUR = USE.format(table="billing.usage_hour", time="hour")

NAMES = "SELECT id, name FROM control.teams WHERE is_eval = :are_test_teams ORDER BY created_at DESC LIMIT 1000"

# Of keys and people alike: a request was made with one or by the other.
NAMES_OF_CALLERS = """
SELECT id, name FROM control.api_keys WHERE id = ANY(:ids)
UNION ALL
SELECT id, display_name FROM control.users WHERE id = ANY(:ids)
"""

MINUTES_ARE_ENOUGH_FOR = 3600  # seconds


async def read_traffic(traces: AsyncConnection, window: Window, teams: Iterable[UUID]) -> Sums[Traffic]:
    query = TRAFFIC_BY_MINUTE if is_short(window) else TRAFFIC_BY_HOUR
    return sort_out(await read(traces, query, window, teams), Traffic)


async def read_use(connection: AsyncConnection, window: Window, teams: Iterable[UUID]) -> Sums[Use]:
    query = USE_BY_REQUEST if is_short(window) else USE_BY_HOUR
    return sort_out(await read(connection, query, window, teams), Use)


async def read_names(connection: AsyncConnection, *, are_test_teams: bool) -> dict[UUID, str]:
    """All teams by their id. Of the test teams, only the newest."""
    rows = await connection.execute(text(NAMES), {"are_test_teams": are_test_teams})
    return {row.id: row.name for row in rows}


async def read_callers(connection: AsyncConnection, ids: Iterable[UUID]) -> dict[UUID, str]:
    """Those whom the reader may see."""
    rows = await connection.execute(text(NAMES_OF_CALLERS), {"ids": list(ids)})
    return {row.id: row.name for row in rows}


def is_short(window: Window) -> bool:
    return window.steps * window.step.total_seconds() <= MINUTES_ARE_ENOUGH_FOR


async def read(connection: AsyncConnection, query: str, window: Window, teams: Iterable[UUID]) -> list[RowMapping]:
    values = {"begin": window.begin, "end": window.end, "step": window.step, "teams": list(teams)}
    return list((await connection.execute(text(query), values)).mappings())


def sort_out[Kind: (Traffic, Use)](rows: Iterable[RowMapping], kind: type[Kind]) -> Sums[Kind]:
    sums: Sums[Kind] = Sums(kind(), {}, {}, {})
    for row in rows:
        numbers: dict[str, Any] = dict(row)
        at: datetime | None = numbers.pop("at")
        team: UUID | None = numbers.pop("team_id")
        model: str | None = numbers.pop("model")
        if at is not None:
            sums.by_time[at] = kind(**numbers)
        elif team is not None:
            sums.by_team[team] = kind(**numbers)
        elif model is not None:
            sums.by_model[model] = kind(**numbers)
        else:
            sums.total = kind(**numbers)
    return sums
