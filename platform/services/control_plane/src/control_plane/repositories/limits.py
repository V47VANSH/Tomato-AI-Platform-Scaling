"""Limits, and how much of them is used."""

import json
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.checks import Covers, LimitCondition, to_store
from control_plane.domain.limits import Counted, LimitPeriod


class Amounts(BaseModel):
    """What may be used. At least one is set."""

    limit_micro_inr: int | None
    limit_tokens: int | None
    limit_requests: int | None


class Used(BaseModel):
    micro_inr: int
    tokens: int
    requests: int


class UsedBy(Used):
    subject: str  # "together", or the name of a person, a team, an application, a model or a provider account


class Limit(Amounts):
    id: UUID
    name: str
    covers: Covers
    chosen_teams: list[UUID]
    for_each: Counted
    period: LimitPeriod
    only_warns: bool
    only_for: list[LimitCondition]
    exceptions: list[LimitCondition]
    used_by: list[UsedBy] = []  # in the period of now, those with the most first


class CompanyLimit(Amounts, Used):
    """What a team is told about a limit of the company. Its own use is only known if the limit is for each team."""

    id: UUID
    name: str
    for_each: Counted
    period: LimitPeriod
    only_warns: bool


class OwnLimit(Amounts, Used):
    """A limit for each person, with what the person who asks has used."""

    id: UUID
    name: str
    is_companys: bool
    period: LimitPeriod
    only_warns: bool


@dataclass(frozen=True)
class NewLimit:
    name: str
    covers: Covers
    chosen_teams: list[UUID]
    for_each: Counted
    period: LimitPeriod
    limit_micro_inr: int | None
    limit_tokens: int | None
    limit_requests: int | None
    only_warns: bool
    only_for: list[LimitCondition]
    exceptions: list[LimitCondition]


LIST_LIMITS = """
SELECT id, name, covers, chosen_teams, for_each, period, limit_micro_inr, limit_tokens, limit_requests, only_warns,
  only_for, exceptions
FROM control.limits WHERE team_id = :team_id ORDER BY name
"""

# A subject is written as "person:<id>", "team:<id>", "application:<team>:<name>", "model:<name>" or "provider:<name>".
LIST_USE = """
SELECT limit_id, micro_inr, tokens, requests, coalesce(CASE split_part(subject, ':', 1)
  WHEN 'person' THEN control.name_of('person', split_part(subject, ':', 2)::uuid)
  WHEN 'team' THEN control.name_of('team', split_part(subject, ':', 2)::uuid)
  WHEN 'application' THEN split_part(subject, ':', 3)
  WHEN 'model' THEN substr(subject, 7)
  WHEN 'provider' THEN substr(subject, 10)
  ELSE subject
END, 'somebody who is gone') AS subject
FROM (
  SELECT *, row_number() OVER (PARTITION BY limit_id ORDER BY micro_inr DESC, tokens DESC, requests DESC) AS place
  FROM billing.limit_use
  WHERE limit_id IN (SELECT id FROM control.limits WHERE team_id = :team_id) AND (ends_at IS NULL OR ends_at > now())
) AS used
WHERE place <= 20
ORDER BY limit_id, place
"""

LIST_COMPANY_LIMITS = "SELECT * FROM control.company_limits(:team_id)"
LIST_LIMITS_OF_PERSON = "SELECT * FROM control.limits_of_person(:team_id, :person_id)"

ADD_LIMIT = """
INSERT INTO control.limits (
  team_id, name, covers, chosen_teams, for_each, period, limit_micro_inr, limit_tokens, limit_requests, only_warns,
  only_for, exceptions
) VALUES (
  :team_id, :name, :covers, :chosen_teams, :for_each, :period, :limit_micro_inr, :limit_tokens, :limit_requests,
  :only_warns, :only_for, :exceptions
) RETURNING id
"""
CHANGE_LIMIT = """
UPDATE control.limits SET name = :name, covers = :covers, chosen_teams = :chosen_teams, for_each = :for_each,
  period = :period, limit_micro_inr = :limit_micro_inr, limit_tokens = :limit_tokens, limit_requests = :limit_requests,
  only_warns = :only_warns, only_for = :only_for, exceptions = :exceptions
WHERE id = :id AND team_id = :team_id
"""
FIND_ACCOUNTS = "SELECT name FROM control.providers WHERE name = ANY (:names)"
REMOVE_LIMIT = "DELETE FROM control.limits WHERE id = :id AND team_id = :team_id"


async def list_limits(connection: AsyncConnection, team_id: UUID, *, with_use: bool) -> list[Limit]:
    values = {"team_id": team_id}
    limits = [Limit(**row) for row in (await connection.execute(text(LIST_LIMITS), values)).mappings()]
    if with_use and limits:
        by_id = {limit.id: limit for limit in limits}
        for row in (await connection.execute(text(LIST_USE), values)).mappings():
            by_id[row["limit_id"]].used_by.append(UsedBy(**row))
    return limits


async def find_accounts(connection: AsyncConnection, names: set[str]) -> set[str]:
    """Those of them that are the name of a provider account."""
    return set(await connection.scalars(text(FIND_ACCOUNTS), {"names": list(names)})) if names else set()


async def list_company_limits(connection: AsyncConnection, team_id: UUID) -> list[CompanyLimit]:
    rows = await connection.execute(text(LIST_COMPANY_LIMITS), {"team_id": team_id})
    return [CompanyLimit(**row) for row in rows.mappings()]


async def list_limits_of_person(connection: AsyncConnection, team_id: UUID, person_id: UUID) -> list[OwnLimit]:
    rows = await connection.execute(text(LIST_LIMITS_OF_PERSON), {"team_id": team_id, "person_id": person_id})
    return [OwnLimit(**row) for row in rows.mappings()]


async def add_limit(connection: AsyncConnection, team_id: UUID, limit: NewLimit) -> UUID:
    limit_id: UUID = (await connection.execute(text(ADD_LIMIT), values_of(team_id, limit))).scalar_one()
    return limit_id


async def change_limit(connection: AsyncConnection, team_id: UUID, limit_id: UUID, limit: NewLimit) -> None:
    await connection.execute(text(CHANGE_LIMIT), {"id": limit_id, **values_of(team_id, limit)})


async def remove_limit(connection: AsyncConnection, team_id: UUID, limit_id: UUID) -> None:
    await connection.execute(text(REMOVE_LIMIT), {"id": limit_id, "team_id": team_id})


def values_of(team_id: UUID, limit: NewLimit) -> dict[str, object]:
    conditions = {"only_for": limit.only_for, "exceptions": limit.exceptions}
    return {
        **vars(limit),
        "team_id": team_id,
        **{name: json.dumps(to_store(wished)) for name, wished in conditions.items()},
    }
