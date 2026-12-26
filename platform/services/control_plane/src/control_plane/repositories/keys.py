"""API keys. What is stored is only their hash, and that never leaves the database again."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


class Key(BaseModel):
    id: UUID
    name: str
    prefix: str  # tmt_Zk3v
    owner_kind: str
    owner_id: UUID | None  # the person, for somebody's own key
    owner: str | None
    role: str | None  # None: the role that its owner has at this moment
    application_id: UUID | None  # None: a person's own key
    application: str
    environment: str
    uses: list[str]
    rpm_limit: int | None
    expires_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    works: bool
    is_renewed: bool  # there is a new key for it


LIST_KEYS = """
SELECT keys.id, keys.name, keys.prefix, keys.owner_kind, keys.owner_user_id AS owner_id, owners.display_name AS owner,
  roles.name AS role, keys.application_id, keys.application, keys.environment, keys.uses, keys.rpm_limit,
  keys.expires_at, keys.revoked_at, keys.created_at,
  keys.revoked_at IS NULL AND (keys.expires_at IS NULL OR keys.expires_at > now())
    AND applications.disabled_at IS NULL
    AND (keys.owner_kind <> 'person' OR (members.user_id IS NOT NULL AND owners.disabled_at IS NULL)) AS works,
  keys.replaced_by IS NOT NULL AS is_renewed
FROM control.api_keys AS keys
LEFT JOIN control.roles ON roles.id = keys.role_id
LEFT JOIN control.applications ON applications.id = keys.application_id
LEFT JOIN control.team_members AS members ON members.team_id = keys.team_id AND members.user_id = keys.owner_user_id
LEFT JOIN control.users AS owners ON owners.id = keys.owner_user_id
WHERE keys.team_id = :team_id
ORDER BY keys.created_at DESC
"""

ADD_KEY = """
INSERT INTO control.api_keys (
  team_id, role_id, owner_kind, owner_user_id, name, prefix, key_hash, uses, application_id, application, environment,
  rpm_limit, expires_at
) VALUES (
  :team_id, :role_id, :owner_kind, :owner_id, :name, :prefix, :key_hash, :uses, :application_id, :application,
  :environment, :rpm_limit, :expires_at
)
RETURNING id
"""

# Only a key that still works: revoking twice must not move the time of the first one.
FIND_WORKING_KEY = """
SELECT id, name, prefix, rpm_limit, owner_user_id AS owner_id
FROM control.api_keys
WHERE team_id = :team_id AND id = :key_id AND revoked_at IS NULL
FOR UPDATE
"""

CHANGE_KEY = (
    "UPDATE control.api_keys SET name = :name, rpm_limit = :rpm_limit WHERE team_id = :team_id AND id = :key_id"
)
REVOKE_KEY = "UPDATE control.api_keys SET revoked_at = now() WHERE team_id = :team_id AND id = :key_id"

REVOKE_BY_PREFIX = """
UPDATE control.api_keys SET revoked_at = now()
WHERE team_id = :team_id AND prefix = :prefix AND revoked_at IS NULL
RETURNING id
"""

FIND_REPORT_KEY = """
SELECT id, team_id, owner_user_id AS owner_id FROM control.api_keys
WHERE key_hash = :hash AND 'reports' = ANY (uses) AND revoked_at IS NULL AND expires_at > now()
"""

# FOR UPDATE: when two people renew it at the same moment, the second one finds a key that already has its end.
FIND_KEY_TO_RENEW = """
SELECT keys.id, keys.name, keys.prefix, keys.role_id, keys.application_id, keys.environment, keys.uses, keys.rpm_limit,
  keys.created_at, keys.expires_at, applications.name AS application, applications.disabled_at IS NOT NULL AS is_off,
  keys.replaced_by IS NOT NULL AS is_renewed
FROM control.api_keys AS keys JOIN control.applications ON applications.id = keys.application_id
WHERE keys.team_id = :team_id AND keys.id = :key_id AND keys.revoked_at IS NULL
  AND (keys.expires_at IS NULL OR keys.expires_at > now())
FOR UPDATE OF keys
"""
END_KEY = """
UPDATE control.api_keys
SET expires_at = least(expires_at, now() + make_interval(hours => :hours)), replaced_by = :new_id
WHERE team_id = :team_id AND id = :key_id
"""


class KeyToRenew(BaseModel):
    id: UUID
    name: str
    prefix: str
    role_id: UUID
    application_id: UUID
    application: str
    environment: str
    uses: list[str]
    rpm_limit: int | None
    created_at: datetime
    expires_at: datetime | None
    is_off: bool  # its application
    is_renewed: bool


class WorkingKey(BaseModel):
    id: UUID
    name: str
    prefix: str
    rpm_limit: int | None
    owner_id: UUID | None


class ReportKey(BaseModel):
    id: UUID
    team_id: UUID
    owner_id: UUID


async def list_keys(connection: AsyncConnection, team_id: UUID) -> list[Key]:
    return [Key(**row) for row in (await connection.execute(text(LIST_KEYS), {"team_id": team_id})).mappings()]


async def add_key(connection: AsyncConnection, values: dict[str, object]) -> UUID:
    key_id: UUID = (await connection.execute(text(ADD_KEY), values)).scalar_one()
    return key_id


async def find_working_key(connection: AsyncConnection, team_id: UUID, key_id: UUID) -> WorkingKey | None:
    rows = await connection.execute(text(FIND_WORKING_KEY), {"team_id": team_id, "key_id": key_id})
    row = rows.mappings().one_or_none()
    return None if row is None else WorkingKey(**row)


async def find_report_key(connection: AsyncConnection, hash: str) -> ReportKey | None:
    """As control_snapshot, because nobody knows yet whose it is."""
    row = (await connection.execute(text(FIND_REPORT_KEY), {"hash": hash})).mappings().one_or_none()
    return None if row is None else ReportKey(**row)


async def change_key(
    connection: AsyncConnection, team_id: UUID, key_id: UUID, name: str, rpm_limit: int | None
) -> None:
    values = {"team_id": team_id, "key_id": key_id, "name": name, "rpm_limit": rpm_limit}
    await connection.execute(text(CHANGE_KEY), values)


async def revoke_key(connection: AsyncConnection, team_id: UUID, key_id: UUID) -> None:
    await connection.execute(text(REVOKE_KEY), {"team_id": team_id, "key_id": key_id})


async def revoke_by_prefix(connection: AsyncConnection, team_id: UUID, prefix: str) -> list[UUID]:
    rows = await connection.execute(text(REVOKE_BY_PREFIX), {"team_id": team_id, "prefix": prefix})
    return list(rows.scalars())


async def find_key_to_renew(connection: AsyncConnection, team_id: UUID, key_id: UUID) -> KeyToRenew | None:
    """None: there is no such key of an application that still works."""
    rows = await connection.execute(text(FIND_KEY_TO_RENEW), {"team_id": team_id, "key_id": key_id})
    row = rows.mappings().one_or_none()
    return None if row is None else KeyToRenew(**row)


async def end_key(connection: AsyncConnection, team_id: UUID, key_id: UUID, new_id: UUID, hours: int) -> None:
    """The old key goes on for a while, so that nothing stops while the new one is put into its place."""
    values = {"team_id": team_id, "key_id": key_id, "new_id": new_id, "hours": hours}
    await connection.execute(text(END_KEY), values)
