"""Roles: the four default ones, those for all teams, and a team's own."""

from collections.abc import Iterable
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.permissions import Permission


class Role(BaseModel):
    id: UUID
    name: str
    is_default: bool  # Viewer, Developer, Manager, Admin. They never change
    is_shared: bool  # the same one in every team
    permissions: list[Permission]


class RoleInUse(Role):
    people: int  # in this team
    keys: int  # that still work


# A team uses its own roles and the shared ones. The Platform team has its own copies of the default roles, which carry
# the platform's rights, so the shared ones would only confuse there.
FITS_THE_TEAM = "(roles.team_id = :team_id OR (roles.team_id IS NULL AND :team_id <> control.platform_team()))"

# "IS NOT DISTINCT FROM": an empty owner means the roles that all teams share.
BELONGS_TO = "roles.team_id IS NOT DISTINCT FROM cast(:owner AS uuid)"

COLUMNS = """
SELECT roles.id, roles.name, roles.is_default, roles.team_id IS NULL AS is_shared,
  ARRAY(
    SELECT permission FROM control.role_permissions WHERE role_id = roles.id ORDER BY permission
  ) AS permissions
"""

LIST_ROLES = f"""
SELECT found.*,
  (SELECT count(*) FROM control.team_members AS members
   WHERE members.role_id = found.id AND members.team_id = :team_id) AS people,
  (SELECT count(*) FROM control.api_keys AS keys
   WHERE keys.role_id = found.id AND keys.team_id = :team_id AND keys.revoked_at IS NULL) AS keys
FROM ({COLUMNS} FROM control.roles WHERE {FITS_THE_TEAM}) AS found
ORDER BY found.is_default DESC, cardinality(found.permissions), found.name
"""  # noqa: S608  all parts are written in this file

# How often a shared role is used, in all teams together.
LIST_SHARED_ROLES = f"""
SELECT found.*,
  (SELECT count(*) FROM control.team_members WHERE role_id = found.id) AS people,
  (SELECT count(*) FROM control.api_keys WHERE role_id = found.id AND revoked_at IS NULL) AS keys
FROM ({COLUMNS} FROM control.roles WHERE roles.team_id IS NULL) AS found
ORDER BY found.is_default DESC, cardinality(found.permissions), found.name
"""  # noqa: S608

FIND_ROLE_FOR_TEAM = f"{COLUMNS} FROM control.roles WHERE roles.id = :role_id AND {FITS_THE_TEAM}"

READ_ROLE = f"{COLUMNS} FROM control.roles WHERE roles.id = :role_id"

FIND_ROLE_OF_OWNER = f"{COLUMNS} FROM control.roles WHERE roles.id = :role_id AND {BELONGS_TO}"

# Whoever changes the same role at the same moment waits here, so what is read after it is right. A default role is not
# found: nobody may change it.
LOCK_ROLE = "SELECT id FROM control.roles WHERE id = :role_id FOR UPDATE"

FIND_SHARED_ROLE = "SELECT id FROM control.roles WHERE team_id IS NULL AND name = :name"

# A team's own role called "admin" beside the default "Admin" would only mislead.
IS_NAME_TAKEN = f"""
SELECT EXISTS (
  SELECT FROM control.roles
  WHERE lower(name) = lower(:name) AND id IS DISTINCT FROM cast(:except_for AS uuid)
    AND ({BELONGS_TO} OR is_default)
)
"""  # noqa: S608

ADD_ROLE = "INSERT INTO control.roles (team_id, name, created_by) VALUES (:owner, :name, :person_id) RETURNING id"
RENAME_ROLE = "UPDATE control.roles SET name = :name WHERE id = :role_id"
REMOVE_ROLE = "DELETE FROM control.roles WHERE id = :role_id"

ADD_PERMISSIONS = """
INSERT INTO control.role_permissions (role_id, team_id, permission)
SELECT :role_id, :owner, unnest(cast(:permissions AS text[]))
"""
REMOVE_PERMISSIONS = """
DELETE FROM control.role_permissions WHERE role_id = :role_id AND permission = ANY(:permissions)
"""

# Also revoked keys: their history names the role.
COUNT_USERS = """
SELECT (SELECT count(*) FROM control.team_members WHERE role_id = :role_id) AS people,
  (SELECT count(*) FROM control.api_keys WHERE role_id = :role_id)
    + (SELECT count(*) FROM control.agents WHERE role_id = :role_id) AS keys
"""


async def list_roles(connection: AsyncConnection, team_id: UUID) -> list[RoleInUse]:
    rows = await connection.execute(text(LIST_ROLES), {"team_id": team_id})
    return [RoleInUse(**row) for row in rows.mappings()]


async def list_shared_roles(connection: AsyncConnection) -> list[RoleInUse]:
    return [RoleInUse(**row) for row in (await connection.execute(text(LIST_SHARED_ROLES))).mappings()]


async def find_role_for_team(connection: AsyncConnection, team_id: UUID, role_id: UUID) -> Role | None:
    """A role that this team can give to its people and keys."""
    rows = await connection.execute(text(FIND_ROLE_FOR_TEAM), {"team_id": team_id, "role_id": role_id})
    row = rows.mappings().one_or_none()
    return None if row is None else Role(**row)


async def read_role(connection: AsyncConnection, role_id: UUID) -> Role:
    """One that somebody has already, so it exists."""
    return Role(**(await connection.execute(text(READ_ROLE), {"role_id": role_id})).mappings().one())


async def find_role_of_owner(connection: AsyncConnection, owner: UUID | None, role_id: UUID) -> Role | None:
    """Find it, and keep others from changing it meanwhile. owner: a team, or None for the roles of all teams."""
    await connection.execute(text(LOCK_ROLE), {"role_id": role_id})
    rows = await connection.execute(text(FIND_ROLE_OF_OWNER), {"owner": owner, "role_id": role_id})
    row = rows.mappings().one_or_none()
    return None if row is None else Role(**row)


async def find_shared_role(connection: AsyncConnection, name: str) -> UUID:
    role_id: UUID = (await connection.execute(text(FIND_SHARED_ROLE), {"name": name})).scalar_one()
    return role_id


async def is_name_taken(connection: AsyncConnection, owner: UUID | None, name: str, except_for: UUID | None) -> bool:
    values = {"owner": owner, "name": name, "except_for": except_for}
    return bool((await connection.execute(text(IS_NAME_TAKEN), values)).scalar_one())


async def add_role(connection: AsyncConnection, owner: UUID | None, name: str, person_id: UUID) -> UUID:
    values = {"owner": owner, "name": name, "person_id": person_id}
    role_id: UUID = (await connection.execute(text(ADD_ROLE), values)).scalar_one()
    return role_id


async def rename_role(connection: AsyncConnection, role_id: UUID, name: str) -> None:
    await connection.execute(text(RENAME_ROLE), {"role_id": role_id, "name": name})


async def remove_role(connection: AsyncConnection, role_id: UUID) -> None:
    await connection.execute(text(REMOVE_ROLE), {"role_id": role_id})


async def add_permissions(
    connection: AsyncConnection, owner: UUID | None, role_id: UUID, permissions: Iterable[str]
) -> None:
    values = {"owner": owner, "role_id": role_id, "permissions": sorted(permissions)}
    await connection.execute(text(ADD_PERMISSIONS), values)


async def remove_permissions(connection: AsyncConnection, role_id: UUID, permissions: Iterable[str]) -> None:
    await connection.execute(text(REMOVE_PERMISSIONS), {"role_id": role_id, "permissions": sorted(permissions)})


async def count_users(connection: AsyncConnection, role_id: UUID) -> tuple[int, int]:
    """How many people have this role, and how many keys have it or had it."""
    row = (await connection.execute(text(COUNT_USERS), {"role_id": role_id})).one()
    return row.people, row.keys
