"""Applications of a team."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.provider_accounts import DataLevel


class Application(BaseModel):
    id: UUID
    name: str
    description: str
    owner_id: UUID | None  # who answers for it
    owner: str | None
    is_disabled: bool
    is_limited: bool  # it gets only what the team has chosen for it by name
    data_level: DataLevel | None  # its requests are at least so sensitive. None: nobody has chosen
    networks: list[str]  # its keys work only from there. Empty: from everywhere
    keys: int  # that still work, or would if it were switched on
    created_at: datetime


# An owner who has left the team is not one any more: nobody answers for it then, and the console says so.
APPLICATIONS = """
SELECT applications.id, applications.name, applications.description,
  members.user_id AS owner_id, owners.display_name AS owner,
  applications.disabled_at IS NOT NULL AS is_disabled, applications.is_limited, applications.data_level,
  applications.networks::text[] AS networks,
  applications.created_at,
  (SELECT count(*) FROM control.api_keys AS keys
   WHERE keys.application_id = applications.id AND keys.revoked_at IS NULL
     AND (keys.expires_at IS NULL OR keys.expires_at > now())) AS keys
FROM control.applications
LEFT JOIN control.team_members AS members
  ON members.team_id = applications.team_id AND members.user_id = applications.owner_user_id
LEFT JOIN control.users AS owners ON owners.id = members.user_id
WHERE applications.team_id = :team_id
"""

LIST_APPLICATIONS = f"{APPLICATIONS} ORDER BY applications.name"
FIND_APPLICATION = f"{APPLICATIONS} AND applications.id = :id FOR UPDATE OF applications"
FIND_BY_NAME = f"{APPLICATIONS} AND applications.name = :name"

ADD_APPLICATION = """
INSERT INTO control.applications (team_id, name, description, owner_user_id, created_by)
VALUES (:team_id, :name, :description, :owner_id, :created_by)
ON CONFLICT (team_id, name) DO NOTHING
RETURNING id
"""

# The first time stays: switching off twice must not move it.
CHANGE_APPLICATION = """
UPDATE control.applications
SET description = :description, owner_user_id = :owner_id, is_limited = :is_limited, data_level = :data_level,
  disabled_at = CASE WHEN :is_disabled THEN coalesce(disabled_at, now()) END
WHERE team_id = :team_id AND id = :id
"""

SET_NETWORKS = """
UPDATE control.applications SET networks = cast(cast(:networks AS text[]) AS cidr[])
WHERE team_id = :team_id AND id = :id
"""


async def list_applications(connection: AsyncConnection, team_id: UUID) -> list[Application]:
    rows = await connection.execute(text(LIST_APPLICATIONS), {"team_id": team_id})
    return [Application(**row) for row in rows.mappings()]


async def find_application(connection: AsyncConnection, team_id: UUID, application_id: UUID) -> Application | None:
    """Nobody else can change it until this transaction ends."""
    rows = await connection.execute(text(FIND_APPLICATION), {"team_id": team_id, "id": application_id})
    row = rows.mappings().one_or_none()
    return None if row is None else Application(**row)


async def find_by_name(connection: AsyncConnection, team_id: UUID, name: str) -> Application | None:
    row = (await connection.execute(text(FIND_BY_NAME), {"team_id": team_id, "name": name})).mappings().one_or_none()
    return None if row is None else Application(**row)


async def add_application(
    connection: AsyncConnection,
    team_id: UUID,
    name: str,
    description: str = "",
    owner_id: UUID | None = None,
    created_by: UUID | None = None,
) -> UUID | None:
    """None: the team has one with this name already."""
    values = {
        "team_id": team_id,
        "name": name,
        "description": description,
        "owner_id": owner_id,
        "created_by": created_by,
    }
    added: UUID | None = (await connection.execute(text(ADD_APPLICATION), values)).scalar_one_or_none()
    return added


async def change_application(
    connection: AsyncConnection,
    team_id: UUID,
    application_id: UUID,
    description: str,
    owner_id: UUID | None,
    *,
    is_disabled: bool,
    is_limited: bool,
    data_level: DataLevel | None,
) -> None:
    values = {
        "team_id": team_id,
        "id": application_id,
        "description": description,
        "owner_id": owner_id,
        "is_disabled": is_disabled,
        "is_limited": is_limited,
        "data_level": data_level,
    }
    await connection.execute(text(CHANGE_APPLICATION), values)


async def set_networks(connection: AsyncConnection, team_id: UUID, application_id: UUID, networks: list[str]) -> None:
    await connection.execute(text(SET_NETWORKS), {"team_id": team_id, "id": application_id, "networks": networks})
