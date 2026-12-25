"""Teams."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.refunds import RefundRules

ADD_TEAM = """
INSERT INTO control.teams (slug, name, default_route_id, is_eval)
VALUES (:slug, :name, :default_route_id, :is_test)
RETURNING id
"""

FIND_SHARED_ROUTE = "SELECT id FROM control.routes WHERE team_id IS NULL AND name = :name"

FIND_TEAM = "SELECT id FROM control.teams WHERE slug = :slug"


async def add_team(
    connection: AsyncConnection, *, slug: str, name: str, default_route_id: UUID | None, is_test: bool
) -> UUID:
    values = {"slug": slug, "name": name, "default_route_id": default_route_id, "is_test": is_test}
    team_id: UUID = (await connection.execute(text(ADD_TEAM), values)).scalar_one()
    return team_id


async def find_shared_route(connection: AsyncConnection, name: str) -> UUID:
    """Raises an error if there is none. A team must not silently get another route than the one chosen for it."""
    route_id: UUID = (await connection.execute(text(FIND_SHARED_ROUTE), {"name": name})).scalar_one()
    return route_id


async def find_team(connection: AsyncConnection, slug: str) -> UUID | None:
    team_id: UUID | None = (await connection.execute(text(FIND_TEAM), {"slug": slug})).scalar_one_or_none()
    return team_id


# For the console.


class Team(BaseModel):
    id: UUID
    slug: str
    name: str
    is_platform: bool
    is_test: bool  # made by the test hook. Its requests are answered by the mock provider or are not in reports


class AdminFromThePlatform(BaseModel):
    """Somebody whom the Platform team, and not this team, made an admin here."""

    person: str
    by: str
    at: datetime


READ_TEAM = "SELECT id, slug, name, is_platform, is_eval AS is_test FROM control.teams WHERE id = :team_id"

READ_ROLE_NAME = """
SELECT roles.name FROM control.team_members AS members JOIN control.roles ON roles.id = members.role_id
WHERE members.team_id = :team_id AND members.user_id = :person_id
"""

# "somebody": the team does not see who works in other teams. The Platform team can say who it was.
LIST_ADMINS_FROM_THE_PLATFORM = """
SELECT coalesce(people.display_name, 'somebody') AS person, coalesce(givers.display_name, 'the Platform team') AS by,
  log.created_at AS at
FROM audit.audit_log AS log
LEFT JOIN control.users AS people ON people.id::text = log.entity_id
LEFT JOIN control.users AS givers ON givers.id::text = log.actor_id
WHERE log.team_id = :team_id AND log.action = 'member.admin_assigned' AND log.created_at > now() - interval '30 days'
ORDER BY log.id DESC
"""


async def read_team(connection: AsyncConnection, team_id: UUID) -> Team:
    return Team(**(await connection.execute(text(READ_TEAM), {"team_id": team_id})).mappings().one())


async def read_role_name(connection: AsyncConnection, team_id: UUID, person_id: UUID) -> str | None:
    rows = await connection.execute(text(READ_ROLE_NAME), {"team_id": team_id, "person_id": person_id})
    name: str | None = rows.scalar_one_or_none()
    return name


async def list_admins_from_the_platform(connection: AsyncConnection, team_id: UUID) -> list[AdminFromThePlatform]:
    rows = await connection.execute(text(LIST_ADMINS_FROM_THE_PLATFORM), {"team_id": team_id})
    return [AdminFromThePlatform(**row) for row in rows.mappings()]


# For the Platform team, which sees all of them.


class TeamLine(Team):
    is_disabled: bool
    members: int
    admins: list[str]  # the names of those who can sign in
    keys: int  # that were not revoked
    month_spent_micro_inr: int
    month_limit_micro_inr: int | None
    month_cap_micro_inr: int | None
    refund_rules: RefundRules | None  # None: it serves no customers


# Test teams come only if somebody asks for them: a day of evaluations can make a thousand.
LIST_TEAMS = """
SELECT teams.id, teams.slug, teams.name, teams.is_platform, teams.is_eval AS is_test,
  teams.status <> 'active' AS is_disabled,
  (SELECT count(*) FROM control.team_members AS members WHERE members.team_id = teams.id) AS members,
  ARRAY(
    SELECT users.display_name
    FROM control.team_members AS members JOIN control.users ON users.id = members.user_id
    WHERE members.team_id = teams.id AND users.disabled_at IS NULL
      AND control.is_admin_role(members.role_id, members.team_id)
    ORDER BY users.display_name
  ) AS admins,
  (SELECT count(*) FROM control.api_keys AS keys WHERE keys.team_id = teams.id AND keys.revoked_at IS NULL) AS keys,
  coalesce((
    SELECT sum(usage.cost_micro_inr) FROM billing.usage_hour AS usage
    WHERE usage.team_id = teams.id AND usage.hour >= date_trunc('month', now(), 'Asia/Kolkata')
  ), 0)::bigint AS month_spent_micro_inr,
  budgets.limit_micro_inr AS month_limit_micro_inr, budgets.ceiling_micro_inr AS month_cap_micro_inr,
  (SELECT to_jsonb(rules) FROM control.refund_rules AS rules WHERE rules.team_id = teams.id) AS refund_rules
FROM control.teams
LEFT JOIN control.budgets ON budgets.team_id = teams.id AND budgets.period = 'month'
WHERE teams.is_eval = :are_test_teams
ORDER BY teams.is_platform DESC, teams.status, teams.name, teams.created_at DESC
LIMIT 500
"""

# By a team or a provider account, because callers write both in front of a name: "team/route" and "account/model".
IS_SLUG_TAKEN = "SELECT control.is_account_name_taken(:slug)"

LOCK_TEAM = """
SELECT name, status <> 'active' AS is_disabled FROM control.teams WHERE id = :team_id FOR UPDATE
"""

CHANGE_TEAM = """
UPDATE control.teams SET name = :name, status = CASE WHEN :is_disabled THEN 'disabled' ELSE 'active' END
WHERE id = :team_id
"""

FIND_ADMIN_ROLE = """
SELECT id FROM control.roles
WHERE is_default AND control.is_admin_role(id, :team_id)
"""


async def list_teams(connection: AsyncConnection, *, are_test_teams: bool) -> list[TeamLine]:
    rows = await connection.execute(text(LIST_TEAMS), {"are_test_teams": are_test_teams})
    return [TeamLine(**row) for row in rows.mappings()]


async def is_slug_taken(connection: AsyncConnection, slug: str) -> bool:
    return bool((await connection.execute(text(IS_SLUG_TAKEN), {"slug": slug})).scalar_one())


async def lock_team(connection: AsyncConnection, team_id: UUID) -> tuple[str, bool] | None:
    """Its name, and whether it is disabled."""
    row = (await connection.execute(text(LOCK_TEAM), {"team_id": team_id})).one_or_none()
    return None if row is None else (row.name, row.is_disabled)


async def change_team(connection: AsyncConnection, team_id: UUID, name: str, *, is_disabled: bool) -> None:
    await connection.execute(text(CHANGE_TEAM), {"team_id": team_id, "name": name, "is_disabled": is_disabled})


async def find_admin_role(connection: AsyncConnection, team_id: UUID) -> UUID:
    """The default role Admin, as this team uses it."""
    role_id: UUID = (await connection.execute(text(FIND_ADMIN_ROLE), {"team_id": team_id})).scalar_one()
    return role_id
