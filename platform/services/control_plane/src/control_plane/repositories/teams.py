"""Teams and their keys."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

ADD_TEAM = """
INSERT INTO control.teams (slug, name, default_route_id, is_eval)
VALUES (:slug, :name, :default_route_id, :is_test)
RETURNING id
"""

FIND_SHARED_ROUTE = "SELECT id FROM control.routes WHERE team_id IS NULL AND name = :name"

FIND_TEAM = "SELECT id FROM control.teams WHERE slug = :slug"

# The role is one of the four that all teams share.
ADD_APPLICATION_KEY = """
INSERT INTO control.api_keys (
  team_id, role_id, owner_kind, name, prefix, key_hash, uses, application, environment, rpm_limit, expires_at
) VALUES (
  :team_id, (SELECT id FROM control.roles WHERE team_id IS NULL AND name = :role), 'application',
  :application, :prefix, :key_hash, :uses, :application, :environment, :rpm_limit, :expires_at
)
RETURNING id
"""

# Only a key that still works: revoking twice must not move the time of the first one.
REVOKE_KEYS = """
UPDATE control.api_keys SET revoked_at = now()
WHERE team_id = :team_id AND prefix = :prefix AND revoked_at IS NULL
RETURNING id
"""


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


async def add_application_key(
    connection: AsyncConnection,
    *,
    team_id: UUID,
    role: str,
    prefix: str,
    key_hash: str,
    uses: list[str],
    application: str,
    environment: str,
    rpm_limit: int | None,
    expires_at: datetime | None,
) -> UUID:
    values = {
        "team_id": team_id,
        "role": role,
        "prefix": prefix,
        "key_hash": key_hash,
        "uses": uses,
        "application": application,
        "environment": environment,
        "rpm_limit": rpm_limit,
        "expires_at": expires_at,
    }
    key_id: UUID = (await connection.execute(text(ADD_APPLICATION_KEY), values)).scalar_one()
    return key_id


async def revoke_keys(connection: AsyncConnection, team_id: UUID, prefix: str) -> list[UUID]:
    rows = await connection.execute(text(REVOKE_KEYS), {"team_id": team_id, "prefix": prefix})
    return list(rows.scalars())
