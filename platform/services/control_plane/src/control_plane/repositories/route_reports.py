"""How the models of one route have done, from the traces of single requests (docs/decisions/0069)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncConnection

PAIRS_SHOWN = 20


class Side(BaseModel):
    """What the answers of one model were like."""

    requests: int
    failed: int  # it did not answer, whatever the reason
    p50_ms: float | None  # these five are about its answers. None: there were none
    p95_ms: float | None
    first_word_ms: float | None  # half of the streams began within this time
    micro_inr_each: float | None
    output_tokens_each: float | None


class Share(Side):
    """One model of the route, with the requests that went to it first."""

    model: str


class Comparison(BaseModel):
    """The same questions, answered by a model of the route and by its shadow."""

    model: str
    shadow: str
    live: Side
    copied: Side


class Pair(BaseModel):
    """One question and its copy. Their texts are on the pages of the two requests."""

    request_id: UUID
    copy_id: UUID
    started_at: datetime
    model: str
    shadow: str
    live_ms: float
    copy_ms: float
    live_micro_inr: int
    copy_micro_inr: int
    copy_error: str | None


def side(prefix: str, table: str, has_answered: str, has_failed: str) -> str:
    """The columns of one side. Every part is written in this file."""
    answers = f"FILTER (WHERE {has_answered})"
    return f"""
  count(*)::bigint AS {prefix}requests, count(*) FILTER (WHERE {has_failed})::bigint AS {prefix}failed,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY {table}.total_ms) {answers} AS {prefix}p50_ms,
  percentile_cont(0.95) WITHIN GROUP (ORDER BY {table}.total_ms) {answers} AS {prefix}p95_ms,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY {table}.first_token_ms) {answers} AS {prefix}first_word_ms,
  (avg({table}.cost_micro_inr) {answers})::float AS {prefix}micro_inr_each,
  (avg({table}.output_tokens) {answers})::float AS {prefix}output_tokens_each"""


# A request counts for the model that was asked first, also if another one helped out in the end. Otherwise a model that
# often fails would look like one that is seldom asked. Requests that name their model did not go by the route.
HAS_ANSWERED_ITSELF = "traces.served_model = firsts.model AND traces.error_code IS NULL"
SHARES = f"""
SELECT firsts.model, {side("", "traces", HAS_ANSWERED_ITSELF, "firsts.outcome <> 'success'")}
FROM telemetry.traces
JOIN telemetry.trace_attempts AS firsts USING (request_id, started_at)
WHERE traces.team_id = :team_id AND traces.started_at >= :begin AND firsts.started_at >= :begin
  AND traces.route = :route AND traces.kind = 'live' AND traces.strategy <> 'direct'
  AND firsts.attempt_no = 1 AND firsts.outcome <> 'caller_left'
GROUP BY firsts.model ORDER BY count(*) DESC, firsts.model
"""  # noqa: S608

# A copy begins when its request has ended, and a request takes less than ten minutes.
PAIRS = """
FROM telemetry.traces AS copies
JOIN telemetry.traces AS originals ON originals.request_id = copies.parent_request_id
  AND originals.team_id = copies.team_id
  AND originals.started_at BETWEEN copies.started_at - interval '10 minutes' AND copies.started_at
WHERE copies.team_id = :team_id AND copies.started_at >= :begin AND copies.route = :route AND copies.kind = 'shadow'
"""
COMPARISONS = f"""
SELECT originals.served_model AS model, copies.requested_model AS shadow,
  {side("live_", "originals", "true", "false")},
  {side("copy_", "copies", "copies.error_code IS NULL", "copies.error_code IS NOT NULL")}
{PAIRS}
GROUP BY 1, 2 ORDER BY count(*) DESC, 1, 2
"""  # noqa: S608
NEWEST_PAIRS = f"""
SELECT originals.request_id, copies.request_id AS copy_id, originals.started_at, originals.served_model AS model,
  copies.requested_model AS shadow, originals.total_ms AS live_ms, copies.total_ms AS copy_ms,
  originals.cost_micro_inr AS live_micro_inr, copies.cost_micro_inr AS copy_micro_inr, copies.error_code AS copy_error
{PAIRS}
ORDER BY copies.started_at DESC LIMIT {PAIRS_SHOWN}
"""  # noqa: S608


async def read_shares(traces: AsyncConnection, team_id: UUID, route: str, begin: datetime) -> list[Share]:
    values = {"team_id": team_id, "route": route, "begin": begin}
    return [Share(**row) for row in (await traces.execute(text(SHARES), values)).mappings()]


async def read_comparisons(traces: AsyncConnection, team_id: UUID, route: str, begin: datetime) -> list[Comparison]:
    values = {"team_id": team_id, "route": route, "begin": begin}
    rows = (await traces.execute(text(COMPARISONS), values)).mappings()
    return [
        Comparison(
            model=row["model"], shadow=row["shadow"], live=read_side(row, "live_"), copied=read_side(row, "copy_")
        )
        for row in rows
    ]


def read_side(row: RowMapping, prefix: str) -> Side:
    return Side(**{name: row[prefix + name] for name in Side.model_fields})


async def read_pairs(traces: AsyncConnection, team_id: UUID, route: str, begin: datetime) -> list[Pair]:
    values = {"team_id": team_id, "route": route, "begin": begin}
    return [Pair(**row) for row in (await traces.execute(text(NEWEST_PAIRS), values)).mappings()]
