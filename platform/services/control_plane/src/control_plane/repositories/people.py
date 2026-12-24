"""People, and what they may do in which team."""

from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.people import Me, TeamName

PLATFORM_TEAM = UUID("00000000-0000-7000-8000-000000000001")  # control.platform_team() in the database

SET_IDENTITY = """
SELECT set_config('app.team', coalesce(cast(:team_id AS text), ''), true), set_config('app.person', :person_id, true)
"""

# Everything that decides about a request, in one question. A team that is disabled has no members any more.
READ_STANDING = """
SELECT users.disabled_at IS NOT NULL AS is_disabled, users.must_change_password,
  CASE WHEN members.role_id IS NOT NULL THEN ARRAY(
    SELECT permission FROM control.role_permissions WHERE role_id = members.role_id
  ) END AS permissions
FROM control.users
LEFT JOIN control.teams ON teams.id = :team_id AND teams.status = 'active'
LEFT JOIN control.team_members AS members ON members.user_id = users.id AND members.team_id = teams.id
WHERE users.id = :person_id
"""

READ_ME = """
SELECT id, email, display_name AS name, must_change_password, disabled_at IS NOT NULL AS is_disabled
FROM control.users WHERE id = :person_id
"""

# Without a team set, the row rules show a person only the teams they belong to.
MY_TEAMS = """
SELECT teams.id, teams.slug, teams.name, teams.is_platform
FROM control.teams
JOIN control.team_members AS members ON members.team_id = teams.id AND members.user_id = :person_id
WHERE teams.status = 'active'
ORDER BY teams.is_platform, teams.name
"""


@dataclass(frozen=True)
class Standing:
    is_disabled: bool
    must_change_password: bool
    permissions: list[str] | None  # None: not a member of this team


async def set_identity(connection: AsyncConnection, team_id: UUID | None, person_id: UUID) -> None:
    """For the row rules, and only until the transaction ends."""
    values = {"team_id": None if team_id is None else str(team_id), "person_id": str(person_id)}
    await connection.execute(text(SET_IDENTITY), values)


async def read_standing(connection: AsyncConnection, person_id: UUID, team_id: UUID) -> Standing | None:
    """None: there is no such person."""
    rows = await connection.execute(text(READ_STANDING), {"person_id": person_id, "team_id": team_id})
    row = rows.mappings().one_or_none()
    return None if row is None else Standing(**row)


async def is_team(connection: AsyncConnection, team_id: UUID) -> bool:
    query = text("SELECT EXISTS (SELECT FROM control.teams WHERE id = :id)")
    return bool((await connection.execute(query, {"id": team_id})).scalar_one())


async def read_me(connection: AsyncConnection, person_id: UUID) -> tuple[Me, bool] | None:
    """The person with their teams, and whether the account is disabled."""
    row = (await connection.execute(text(READ_ME), {"person_id": person_id})).mappings().one_or_none()
    if row is None:
        return None
    teams = (await connection.execute(text(MY_TEAMS), {"person_id": person_id})).mappings()
    values = dict(row)
    is_disabled = bool(values.pop("is_disabled"))
    return Me(**values, teams=[TeamName(**team) for team in teams]), is_disabled


# Accounts, for whoever manages them. As control_platform, which sees all people.


class Account(BaseModel):
    id: UUID
    email: str
    name: str
    is_disabled: bool
    must_change_password: bool
    teams: list[str]  # the names


LIST_ACCOUNTS = """
SELECT users.id, users.email, users.display_name AS name, users.disabled_at IS NOT NULL AS is_disabled,
  users.must_change_password,
  coalesce(array_agg(teams.name ORDER BY teams.name) FILTER (WHERE teams.id IS NOT NULL), '{}') AS teams
FROM control.users
LEFT JOIN control.team_members AS members ON members.user_id = users.id
LEFT JOIN control.teams ON teams.id = members.team_id AND teams.status = 'active'
GROUP BY users.id
ORDER BY users.display_name, users.email
"""

ADD_ACCOUNT = """
INSERT INTO control.users (id, email, display_name, must_change_password)
VALUES (:id, :email, :name, :must_change_password)
"""

CHANGE_PASSWORD_NEEDED = "UPDATE control.users SET must_change_password = :is_needed WHERE id = :id"  # noqa: S105

DISABLE = "UPDATE control.users SET disabled_at = now() WHERE id = :id AND disabled_at IS NULL"
ENABLE = "UPDATE control.users SET disabled_at = NULL WHERE id = :id AND disabled_at IS NOT NULL"

TEAMS_WITH_NO_OTHER_ADMIN = """
SELECT teams.name
FROM control.team_members AS theirs
JOIN control.teams ON teams.id = theirs.team_id AND teams.status = 'active'
WHERE theirs.user_id = :person_id AND control.is_admin_role(theirs.role_id, theirs.team_id) AND NOT EXISTS (
  SELECT FROM control.team_members AS others
  JOIN control.users ON users.id = others.user_id AND users.disabled_at IS NULL
  WHERE others.team_id = theirs.team_id AND others.user_id <> :person_id
    AND control.is_admin_role(others.role_id, others.team_id)
)
ORDER BY teams.name
"""

HAS_PLATFORM_ADMIN = """
SELECT EXISTS (
  SELECT FROM control.team_members AS members
  JOIN control.users ON users.id = members.user_id AND users.disabled_at IS NULL
  WHERE members.team_id = control.platform_team()
    AND control.is_admin_role(members.role_id, control.platform_team())
)
"""

ADD_PLATFORM_ADMIN = """
INSERT INTO control.team_members (team_id, user_id, role_id)
SELECT team_id, :person_id, id FROM control.roles
WHERE control.is_admin_role(id, control.platform_team())
"""


async def wait_for_turn(connection: AsyncConnection, what: str) -> None:
    """One at a time until the end of the transaction, among all that wait for the same thing."""
    await connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:what, 0))"), {"what": what})


async def list_accounts(connection: AsyncConnection) -> list[Account]:
    return [Account(**row) for row in (await connection.execute(text(LIST_ACCOUNTS))).mappings()]


async def find_account(connection: AsyncConnection, email: str) -> UUID | None:
    query = text("SELECT id FROM control.users WHERE email = :email")
    found: UUID | None = (await connection.execute(query, {"email": email})).scalar_one_or_none()
    return found


async def read_email(connection: AsyncConnection, person_id: UUID) -> str | None:
    query = text("SELECT email FROM control.users WHERE id = :id")
    email: str | None = (await connection.execute(query, {"id": person_id})).scalar_one_or_none()
    return email


async def add_account(
    connection: AsyncConnection, person_id: UUID, email: str, name: str, *, must_change_password: bool
) -> None:
    values = {"id": person_id, "email": email, "name": name, "must_change_password": must_change_password}
    await connection.execute(text(ADD_ACCOUNT), values)


async def can_sign_in(connection: AsyncConnection, person_id: UUID) -> bool:
    query = text("SELECT EXISTS (SELECT FROM control.users WHERE id = :id AND disabled_at IS NULL)")
    return bool((await connection.execute(query, {"id": person_id})).scalar_one())


async def set_password_needed(connection: AsyncConnection, person_id: UUID, *, is_needed: bool) -> None:
    await connection.execute(text(CHANGE_PASSWORD_NEEDED), {"id": person_id, "is_needed": is_needed})


async def set_disabled(connection: AsyncConnection, person_id: UUID, *, is_disabled: bool) -> bool:
    """Return whether that was new."""
    result = await connection.execute(text(DISABLE if is_disabled else ENABLE), {"id": person_id})
    return result.rowcount == 1


async def list_teams_with_no_other_admin(connection: AsyncConnection, person_id: UUID) -> list[str]:
    return list((await connection.execute(text(TEAMS_WITH_NO_OTHER_ADMIN), {"person_id": person_id})).scalars())


async def has_platform_admin(connection: AsyncConnection) -> bool:
    return bool((await connection.execute(text(HAS_PLATFORM_ADMIN))).scalar_one())


async def add_platform_admin(connection: AsyncConnection, person_id: UUID) -> None:
    await connection.execute(text(ADD_PLATFORM_ADMIN), {"person_id": person_id})
