"""What people thought of the answers."""

from collections.abc import Iterable
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.repositories.traces import Trace

Reason = Literal["wrong", "incomplete", "not_followed", "harmful", "other"]


class Opinion(BaseModel):
    is_good: bool
    reason: Reason | None


class OpinionsOfARequest(BaseModel):
    mine: Opinion | None
    good: int
    bad: int


class OpinionsOfAModel(BaseModel):
    model: str
    good: int
    bad: int


SAVE = """
INSERT INTO control.opinions (team_id, request_id, person_id, is_good, reason, application, route, model)
VALUES (:team_id, :request_id, :person_id, :is_good, :reason, :application, :route, :model)
ON CONFLICT (team_id, request_id, person_id) DO UPDATE
SET is_good = EXCLUDED.is_good, reason = EXCLUDED.reason, created_at = now()
"""
REMOVE = """
DELETE FROM control.opinions WHERE team_id = :team_id AND request_id = :request_id AND person_id = :person_id
"""
OF_ONE_REQUEST = """
SELECT person_id = :person_id AS is_mine, is_good, reason FROM control.opinions
WHERE team_id = :team_id AND request_id = :request_id
"""
BY_MODEL = """
SELECT model, count(*) FILTER (WHERE is_good) AS good, count(*) FILTER (WHERE NOT is_good) AS bad
FROM control.opinions WHERE created_at >= :begin AND team_id = ANY(:teams) AND model IS NOT NULL
  AND (cast(:route AS text) IS NULL OR route = :route)
GROUP BY model ORDER BY count(*) DESC, model
"""


async def save(connection: AsyncConnection, trace: Trace, person_id: UUID, opinion: Opinion) -> None:
    values = {
        "team_id": trace.team_id,
        "request_id": trace.request_id,
        "person_id": person_id,
        "application": trace.application,
        "route": trace.route,
        "model": trace.served_model,
        **opinion.model_dump(),
    }
    await connection.execute(text(SAVE), values)


async def remove(connection: AsyncConnection, team_id: UUID, request_id: UUID, person_id: UUID) -> bool:
    """False: there was none."""
    values = {"team_id": team_id, "request_id": request_id, "person_id": person_id}
    return (await connection.execute(text(REMOVE), values)).rowcount > 0


async def read_of_request(
    connection: AsyncConnection, team_id: UUID, request_id: UUID, person_id: UUID
) -> OpinionsOfARequest:
    values = {"team_id": team_id, "request_id": request_id, "person_id": person_id}
    found = (await connection.execute(text(OF_ONE_REQUEST), values)).all()
    mine = next((Opinion(is_good=one.is_good, reason=one.reason) for one in found if one.is_mine), None)
    good = sum(one.is_good for one in found)
    return OpinionsOfARequest(mine=mine, good=good, bad=len(found) - good)


async def read_by_model(
    connection: AsyncConnection, begin: datetime, teams: Iterable[UUID], route: str | None = None
) -> list[OpinionsOfAModel]:
    """route: only answers that came through it."""
    rows = await connection.execute(text(BY_MODEL), {"begin": begin, "teams": list(teams), "route": route})
    return [OpinionsOfAModel(**row) for row in rows.mappings()]
