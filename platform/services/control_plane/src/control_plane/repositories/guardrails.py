"""Groups of checks, and the policies that say when they run."""

import json
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.checks import Covers, GuardrailCheck, Place, PolicyCondition, to_store


class GuardrailGroup(BaseModel):
    id: UUID
    name: str
    description: str
    owner: str | None  # the team that gave it to us. None: it is our own
    has_team: bool  # False: we know about it, but may not use it
    checks: list[GuardrailCheck] | None  # None: only its owner sees what it looks for
    kinds: list[str]
    used_by: int  # how many of our policies


@dataclass(frozen=True)
class NewGroup:
    name: str
    description: str
    checks: list[GuardrailCheck]


class Policy(BaseModel):
    id: UUID
    name: str
    group_id: UUID
    group_name: str
    kinds: list[str]
    covers: Covers
    chosen_teams: list[UUID]
    places: list[Place]
    is_on: bool
    only_watches: bool
    only_for: list[PolicyCondition]
    exceptions: list[PolicyCondition]
    message: str


class CompanyPolicy(BaseModel):
    """What a team is told about a rule of the company."""

    id: UUID
    name: str
    group_name: str
    kinds: list[str]
    places: list[Place]
    only_watches: bool


@dataclass(frozen=True)
class NewPolicy:
    name: str
    group_id: UUID
    covers: Covers
    chosen_teams: list[UUID]
    places: list[Place]
    is_on: bool
    only_watches: bool
    only_for: list[PolicyCondition]
    exceptions: list[PolicyCondition]
    message: str


KINDS = "ARRAY(SELECT DISTINCT found ->> 'kind' FROM jsonb_array_elements(groups.checks) AS found ORDER BY 1)"

LIST_GROUPS = f"""
SELECT groups.id, groups.description, {KINDS} AS kinds, opened.thing_id IS NOT NULL AS has_team,
  CASE WHEN groups.team_id = :team_id THEN groups.name ELSE things.name_for_others END AS name,
  CASE WHEN groups.team_id <> :team_id THEN control.name_of('team', groups.team_id) END AS owner,
  CASE WHEN groups.team_id = :team_id THEN groups.checks END AS checks,
  (SELECT count(*) FROM control.policies WHERE policies.team_id = :team_id AND group_id = groups.id) AS used_by
FROM control.guardrail_groups AS groups
JOIN control.things ON things.id = groups.id
LEFT JOIN control.opened_things(:team_id) AS opened ON opened.thing_id = groups.id
WHERE groups.id IN (SELECT control.known_things(:team_id))
ORDER BY groups.team_id = :team_id DESC, name
"""  # noqa: S608  both parts are written in this file

ADD_GROUP = """
INSERT INTO control.guardrail_groups (team_id, name, description, checks)
VALUES (:team_id, :name, :description, :checks) RETURNING id
"""
CHANGE_GROUP = """
UPDATE control.guardrail_groups SET name = :name, description = :description, checks = :checks
WHERE id = :id AND team_id = :team_id
"""
REMOVE_GROUP = "DELETE FROM control.guardrail_groups WHERE id = :id AND team_id = :team_id"

# A group that others were given can be in their policies too, and we do not see those. The database refuses then.
LIST_POLICIES = f"""
SELECT policies.id, policies.name, group_id, covers, chosen_teams, places, is_on, only_watches, only_for, exceptions,
  message, groups.kinds, coalesce(groups.name, '(no longer yours)') AS group_name
FROM control.policies
LEFT JOIN (
  SELECT groups.id, {KINDS} AS kinds,
    CASE WHEN groups.team_id = :team_id THEN groups.name ELSE things.name_for_others END AS name
  FROM control.guardrail_groups AS groups JOIN control.things ON things.id = groups.id
) AS groups ON groups.id = group_id
WHERE policies.team_id = :team_id
ORDER BY policies.name
"""  # noqa: S608

LIST_COMPANY_POLICIES = "SELECT * FROM control.company_policies(:team_id)"

ADD_POLICY = """
INSERT INTO control.policies (
  team_id, name, group_id, covers, chosen_teams, places, is_on, only_watches, only_for, exceptions, message
) VALUES (
  :team_id, :name, :group_id, :covers, :chosen_teams, :places, :is_on, :only_watches, :only_for, :exceptions, :message
) RETURNING id
"""
CHANGE_POLICY = """
UPDATE control.policies SET name = :name, group_id = :group_id, covers = :covers, chosen_teams = :chosen_teams,
  places = :places, is_on = :is_on, only_watches = :only_watches, only_for = :only_for, exceptions = :exceptions,
  message = :message
WHERE id = :id AND team_id = :team_id
"""
# Whom a check can ask: an approved model or call that this team may use. A call must be able to carry a text.
WHO_CAN_CHECK = """
SELECT models.id, models.kind
FROM control.models JOIN control.providers ON providers.id = models.provider_id
WHERE models.id IN (SELECT thing_id FROM control.opened_things(:team_id))
  AND models.is_approved AND providers.is_approved
  AND (models.kind = 'moderation' OR (models.kind = 'service' AND models.upstream_name ~ '^(POST|PUT) .*[^/]$'))
"""

REMOVE_POLICY = "DELETE FROM control.policies WHERE id = :id AND team_id = :team_id"


async def list_groups(connection: AsyncConnection, team_id: UUID) -> list[GuardrailGroup]:
    """The team's own, and those that other teams share with it."""
    rows = await connection.execute(text(LIST_GROUPS), {"team_id": team_id})
    return [GuardrailGroup(**row) for row in rows.mappings()]


async def add_group(connection: AsyncConnection, team_id: UUID, group: NewGroup) -> UUID:
    group_id: UUID = (await connection.execute(text(ADD_GROUP), values_of_group(team_id, group))).scalar_one()
    return group_id


async def change_group(connection: AsyncConnection, team_id: UUID, group_id: UUID, group: NewGroup) -> None:
    await connection.execute(text(CHANGE_GROUP), {"id": group_id, **values_of_group(team_id, group)})


async def remove_group(connection: AsyncConnection, team_id: UUID, group_id: UUID) -> None:
    await connection.execute(text(REMOVE_GROUP), {"id": group_id, "team_id": team_id})


def values_of_group(team_id: UUID, group: NewGroup) -> dict[str, object]:
    checks = json.dumps(to_store(group.checks))
    return {"team_id": team_id, "name": group.name, "description": group.description, "checks": checks}


async def list_policies(connection: AsyncConnection, team_id: UUID) -> list[Policy]:
    rows = await connection.execute(text(LIST_POLICIES), {"team_id": team_id})
    return [Policy(**{**row, "kinds": row["kinds"] or []}) for row in rows.mappings()]


async def list_company_policies(connection: AsyncConnection, team_id: UUID) -> list[CompanyPolicy]:
    """Those that cover this team and that are switched on."""
    rows = await connection.execute(text(LIST_COMPANY_POLICIES), {"team_id": team_id})
    return [CompanyPolicy(**row) for row in rows.mappings()]


async def read_who_can_check(connection: AsyncConnection, team_id: UUID) -> dict[UUID, str]:
    """The ids of models and web services, with their kinds."""
    rows = await connection.execute(text(WHO_CAN_CHECK), {"team_id": team_id})
    return {row.id: row.kind for row in rows}


async def add_policy(connection: AsyncConnection, team_id: UUID, policy: NewPolicy) -> UUID:
    policy_id: UUID = (await connection.execute(text(ADD_POLICY), values_of_policy(team_id, policy))).scalar_one()
    return policy_id


async def change_policy(connection: AsyncConnection, team_id: UUID, policy_id: UUID, policy: NewPolicy) -> None:
    await connection.execute(text(CHANGE_POLICY), {"id": policy_id, **values_of_policy(team_id, policy)})


async def remove_policy(connection: AsyncConnection, team_id: UUID, policy_id: UUID) -> None:
    await connection.execute(text(REMOVE_POLICY), {"id": policy_id, "team_id": team_id})


def values_of_policy(team_id: UUID, policy: NewPolicy) -> dict[str, object]:
    conditions = {"only_for": policy.only_for, "exceptions": policy.exceptions}
    return {
        **vars(policy),
        "team_id": team_id,
        **{name: json.dumps(to_store(wished)) for name, wished in conditions.items()},
    }
