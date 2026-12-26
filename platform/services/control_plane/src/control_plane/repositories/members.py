"""Who belongs to a team, with which role."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


class Member(BaseModel):
    id: UUID
    name: str
    email: str | None  # None: hidden from whoever does not manage people
    role_id: UUID
    role: str
    is_disabled: bool
    since: datetime


LIST_MEMBERS = """
SELECT users.id, users.display_name AS name, users.email, roles.id AS role_id, roles.name AS role,
  users.disabled_at IS NOT NULL AS is_disabled, members.created_at AS since
FROM control.team_members AS members
JOIN control.users ON users.id = members.user_id
JOIN control.roles ON roles.id = members.role_id
WHERE members.team_id = :team_id
ORDER BY users.display_name, users.email
"""

FIND_PERSON = "SELECT control.find_person(:email)"  # finds only the exact address, and tells only the id

ADD_MEMBER = """
INSERT INTO control.team_members (team_id, user_id, role_id) VALUES (:team_id, :person_id, :role_id)
ON CONFLICT DO NOTHING
"""

# FOR UPDATE: whoever changes the same member at the same moment waits, so "before" in the audit log is right.
READ_ROLE_OF = """
SELECT role_id FROM control.team_members WHERE team_id = :team_id AND user_id = :person_id FOR UPDATE
"""

SET_ROLE_OF = """
UPDATE control.team_members SET role_id = :role_id WHERE team_id = :team_id AND user_id = :person_id
"""

REMOVE_MEMBER = "DELETE FROM control.team_members WHERE team_id = :team_id AND user_id = :person_id"


async def list_members(connection: AsyncConnection, team_id: UUID) -> list[Member]:
    rows = await connection.execute(text(LIST_MEMBERS), {"team_id": team_id})
    return [Member(**row) for row in rows.mappings()]


async def find_person(connection: AsyncConnection, email: str) -> UUID | None:
    person_id: UUID | None = (await connection.execute(text(FIND_PERSON), {"email": email})).scalar_one()
    return person_id


async def add_member(connection: AsyncConnection, team_id: UUID, person_id: UUID, role_id: UUID) -> bool:
    """Return False if they belong to the team already."""
    values = {"team_id": team_id, "person_id": person_id, "role_id": role_id}
    return (await connection.execute(text(ADD_MEMBER), values)).rowcount == 1


async def read_role_of(connection: AsyncConnection, team_id: UUID, person_id: UUID) -> UUID | None:
    values = {"team_id": team_id, "person_id": person_id}
    role_id: UUID | None = (await connection.execute(text(READ_ROLE_OF), values)).scalar_one_or_none()
    return role_id


async def set_role_of(connection: AsyncConnection, team_id: UUID, person_id: UUID, role_id: UUID) -> None:
    values = {"team_id": team_id, "person_id": person_id, "role_id": role_id}
    await connection.execute(text(SET_ROLE_OF), values)


async def remove_member(connection: AsyncConnection, team_id: UUID, person_id: UUID) -> None:
    await connection.execute(text(REMOVE_MEMBER), {"team_id": team_id, "person_id": person_id})
