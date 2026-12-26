"""People, and what they may do in which team."""

from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.people import Me, Session, SignedIn, TeamName

PLATFORM_TEAM = UUID("00000000-0000-7000-8000-000000000001")  # control.platform_team() in the database

SET_IDENTITY = """
SELECT set_config('app.team', coalesce(cast(:team_id AS text), ''), true), set_config('app.person', :person_id, true)
"""

# Whoever has signed out, or got a new password, cannot go on with an old token. date_trunc: a token knows its own time
# only to the second.
SESSION_IS_OVER = """
(
  EXISTS (SELECT FROM control.ended_sessions WHERE session_id = :session_id)
  OR coalesce(
    :token_made_at < date_trunc('second', users.sessions_end_before)
    AND users.kept_session IS DISTINCT FROM :session_id, false
  )
)
"""

# Everything that decides about a request, in one question. A team that is disabled has no members any more.
READ_STANDING = f"""
SELECT users.disabled_at IS NOT NULL AS is_disabled, users.must_change_password, {SESSION_IS_OVER} AS is_over,
  members.role_id, CASE WHEN members.role_id IS NOT NULL THEN ARRAY(
    SELECT permission FROM control.role_permissions WHERE role_id = members.role_id
  ) END AS permissions
FROM control.users
LEFT JOIN control.teams ON teams.id = :team_id AND teams.status = 'active'
LEFT JOIN control.team_members AS members ON members.user_id = users.id AND members.team_id = teams.id
WHERE users.id = :person_id
"""  # noqa: S608  both parts are written in this file

READ_ME = f"""
SELECT id, email, display_name AS name, must_change_password, disabled_at IS NOT NULL AS is_disabled,
  {SESSION_IS_OVER} AS is_over
FROM control.users WHERE id = :person_id
"""  # noqa: S608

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
    is_over: bool  # the session, not the account
    is_disabled: bool
    must_change_password: bool
    role_id: UUID | None  # None: not a member of this team
    permissions: list[str] | None  # the same


async def set_identity(connection: AsyncConnection, team_id: UUID | None, person_id: UUID) -> None:
    """For the row rules, and only until the transaction ends."""
    values = {"team_id": None if team_id is None else str(team_id), "person_id": str(person_id)}
    await connection.execute(text(SET_IDENTITY), values)


def describe_session(session: Session | None) -> dict[str, object]:
    return {
        "session_id": session.id if session else None,
        "token_made_at": session.token_made_at if session else None,
    }


async def read_standing(
    connection: AsyncConnection, person_id: UUID, team_id: UUID, session: Session | None = None
) -> Standing | None:
    """None: there is no such person. session: of whoever is asking. Without one, nothing is asked about it."""
    values = {"person_id": person_id, "team_id": team_id, **describe_session(session)}
    row = (await connection.execute(text(READ_STANDING), values)).mappings().one_or_none()
    return None if row is None else Standing(**row)


async def is_team(connection: AsyncConnection, team_id: UUID) -> bool:
    query = text("SELECT EXISTS (SELECT FROM control.teams WHERE id = :id)")
    return bool((await connection.execute(query, {"id": team_id})).scalar_one())


@dataclass(frozen=True)
class MyAccount:
    me: Me
    is_disabled: bool
    is_over: bool  # the session


async def read_me(connection: AsyncConnection, person: SignedIn) -> MyAccount | None:
    """The person with their teams."""
    values = {"person_id": person.id, **describe_session(person.session)}
    row = (await connection.execute(text(READ_ME), values)).mappings().one_or_none()
    if row is None:
        return None
    teams = (await connection.execute(text(MY_TEAMS), {"person_id": person.id})).mappings()
    me = Me(
        id=row["id"],
        email=row["email"],
        name=row["name"],
        must_change_password=row["must_change_password"],
        teams=[TeamName(**team) for team in teams],
    )
    return MyAccount(me, row["is_disabled"], row["is_over"])


# Signing out. Rows that have nothing left to do are swept away on the way.
FORGET_OLD_SESSIONS = "DELETE FROM control.ended_sessions WHERE ends_at < now()"

END_SESSION = """
INSERT INTO control.ended_sessions (session_id, user_id, ends_at)
SELECT :session_id, id, :ends_at FROM control.users WHERE id = :person_id
ON CONFLICT (session_id) DO NOTHING
"""


async def end_session(connection: AsyncConnection, person: SignedIn) -> bool:
    """Return whether that was new. Somebody without an account here has nothing that could be ended."""
    await connection.execute(text(FORGET_OLD_SESSIONS))
    values = {"session_id": person.session.id, "ends_at": person.session.token_ends_at, "person_id": person.id}
    return (await connection.execute(text(END_SESSION), values)).rowcount == 1


# Accounts, for whoever manages them. As control_platform, which sees all people.


class Account(BaseModel):
    id: UUID
    email: str | None  # None: hidden from whoever does not manage people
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

NOTE_NEW_PASSWORD = """
UPDATE control.users
SET must_change_password = :is_temporary, sessions_end_before = now(), kept_session = :kept_session
WHERE id = :id
"""  # noqa: S105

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


async def note_new_password(
    connection: AsyncConnection, person_id: UUID, *, is_temporary: bool, kept_session: UUID | None
) -> None:
    """Every session ends but the kept one, in which the person chose the password."""
    values = {"id": person_id, "is_temporary": is_temporary, "kept_session": kept_session}
    await connection.execute(text(NOTE_NEW_PASSWORD), values)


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
