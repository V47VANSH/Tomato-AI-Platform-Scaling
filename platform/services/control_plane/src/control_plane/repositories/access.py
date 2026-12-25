"""Things, and who may use them. The rule itself is in the database (sql_0015/3_the_rule.sql)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.things import Kind, May, Receiver


@dataclass(frozen=True)
class Viewer:
    """Who is looking, and from which team."""

    team_id: UUID
    person_id: UUID
    role_id: UUID | None  # None: somebody of the Platform team who only looks


class Thing(BaseModel):
    """Something that this team knows about, as this person sees it."""

    id: UUID
    kind: Kind
    name: str  # what this team writes when it uses it
    box: str | None  # the provider account of a model. Whoever has it has everything in it
    owner_id: UUID  # a team
    owner: str
    is_ours: bool
    is_on: bool
    is_approved: bool  # False: only its own team can use it so far
    is_listed: bool  # others may see it, and ask for it
    has_team: bool  # this team as a whole has got it
    team_until: datetime | None
    is_kept: bool  # and keeps it for those whom it chose
    is_mine: bool  # this person may use it now
    mine_until: datetime | None
    given_to: list[Receiver]  # the grants of the owner that reach this person
    is_asked_for: bool  # by this person, and nobody has decided yet
    may_manage: bool  # this person may change its access list, because somebody gave them this one thing


class Grant(BaseModel):
    """One line of an access list."""

    id: UUID
    may: May
    to_kind: Receiver
    to_id: UUID | None
    to_name: str | None  # of the role, person or application
    to_team_id: UUID | None
    to_team: str | None
    is_ours: bool  # this team gave it, so this team can take it back
    is_from_owner: bool
    is_for_box: bool  # given with the whole box, and not for this thing alone
    given_by: str | None  # None: a service did it, or somebody of another team
    given_at: datetime
    ends_at: datetime | None
    is_over: bool


THINGS = """
SELECT things.id, things.kind, boxes.name AS box,
  CASE WHEN things.team_id = :team_id THEN things.name ELSE things.name_for_others END AS name,
  things.team_id = :team_id AS is_ours, things.team_id AS owner_id, control.name_of('team', things.team_id) AS owner,
  things.is_on, things.is_approved, things.is_listed,
  opened.thing_id IS NOT NULL AS has_team, opened.ends_at AS team_until,
  EXISTS (
    SELECT FROM control.kept_things WHERE team_id = :team_id AND thing_id IN (things.id, things.box_id)
  ) AS is_kept,
  mine.thing_id IS NOT NULL AS is_mine, mine.ends_at AS mine_until,
  ARRAY(
    SELECT DISTINCT to_kind FROM control.grants
    WHERE thing_id IN (things.id, things.box_id) AND given_in_team_id = things.team_id AND may = 'use'
      AND (ends_at IS NULL OR ends_at > now())
      AND (to_kind = 'everyone' OR (to_team_id = :team_id AND coalesce(to_id IN (:role_id, :person_id), true)))
  ) AS given_to,
  EXISTS (
    SELECT FROM control.change_requests
    WHERE kind = 'access' AND status = 'waiting' AND requested_by = :person_id
      AND proposal ->> 'thing_id' = things.id::text
  ) AS is_asked_for,
  EXISTS (
    SELECT FROM control.grants
    WHERE thing_id IN (things.id, things.box_id) AND given_in_team_id = :team_id AND may = 'manage'
      AND to_id IN (:role_id, :person_id) AND (ends_at IS NULL OR ends_at > now())
  ) AS may_manage
FROM control.things
LEFT JOIN control.things AS boxes ON boxes.id = things.box_id
LEFT JOIN control.opened_things(:team_id) AS opened ON opened.thing_id = things.id
LEFT JOIN control.usable_things(:team_id, :role_id, :person_id) AS mine ON mine.thing_id = things.id
WHERE things.id IN (SELECT control.known_things(:team_id))
"""

LIST_THINGS = f"{THINGS} ORDER BY things.kind, boxes.name, things.name"
READ_THING = f"{THINGS} AND things.id = :thing_id"

LIST_GRANTS = """
SELECT grants.id, grants.may, grants.to_kind, grants.to_id, control.name_of(grants.to_kind, grants.to_id) AS to_name,
  grants.to_team_id, control.name_of('team', grants.to_team_id) AS to_team,
  grants.given_in_team_id = :team_id AS is_ours, grants.given_in_team_id = things.team_id AS is_from_owner,
  grants.thing_id <> things.id AS is_for_box, givers.display_name AS given_by, grants.created_at AS given_at,
  grants.ends_at, coalesce(grants.ends_at <= now(), false) AS is_over
FROM control.things
JOIN control.grants ON grants.thing_id IN (things.id, things.box_id)
LEFT JOIN control.users AS givers ON givers.id = grants.given_by
WHERE things.id = :thing_id AND (
  grants.given_in_team_id = :team_id
  OR (grants.given_in_team_id = things.team_id AND (grants.to_kind = 'everyone' OR grants.to_team_id = :team_id))
)
ORDER BY is_from_owner DESC, grants.to_kind, to_team, to_name, grants.may
"""

# Given again: only the end can be another one.
GIVE = """
INSERT INTO control.grants (thing_id, given_in_team_id, may, to_kind, to_team_id, to_id, given_by, ends_at)
VALUES (:thing_id, :given_in, :may, :to_kind, :to_team_id, :to_id, :given_by, :ends_at)
ON CONFLICT (thing_id, given_in_team_id, may, to_kind, to_team_id, to_id)
DO UPDATE SET ends_at = excluded.ends_at, given_by = excluded.given_by
RETURNING id
"""

TAKE_BACK = "DELETE FROM control.grants WHERE id = :grant_id AND given_in_team_id = :team_id RETURNING id"
LIST_THING = "UPDATE control.things SET is_listed = :is_listed WHERE id = :thing_id AND team_id = :team_id"
KEEP = "INSERT INTO control.kept_things (team_id, thing_id) VALUES (:team_id, :thing_id) ON CONFLICT DO NOTHING"
STOP_KEEPING = "DELETE FROM control.kept_things WHERE team_id = :team_id AND thing_id = :thing_id"
IS_KEPT_ITSELF = "SELECT EXISTS (SELECT FROM control.kept_things WHERE team_id = :team_id AND thing_id = :thing_id)"

IS_IN_TEAM = "SELECT control.is_in_team(:kind, :team_id, :id), control.name_of(:kind, :id)"
IS_OPENED = """
SELECT EXISTS (
  SELECT FROM control.opened_things(:team_id, :role_id, :person_id, :application_id) WHERE thing_id = :thing_id
)
"""


class OtherTeam(BaseModel):
    """All that others learn about a team."""

    id: UUID
    slug: str
    name: str


async def list_things(connection: AsyncConnection, viewer: Viewer) -> list[Thing]:
    rows = await connection.execute(text(LIST_THINGS), vars(viewer))
    return [Thing(**row) for row in rows.mappings()]


async def read_thing(connection: AsyncConnection, viewer: Viewer, thing_id: UUID) -> Thing | None:
    """None: there is no such thing, or this team does not know about it."""
    row = (await connection.execute(text(READ_THING), {**vars(viewer), "thing_id": thing_id})).mappings().one_or_none()
    return None if row is None else Thing(**row)


async def list_grants(connection: AsyncConnection, team_id: UUID, thing_id: UUID) -> list[Grant]:
    """Those that this team gave, and those that it got from the owner."""
    rows = await connection.execute(text(LIST_GRANTS), {"team_id": team_id, "thing_id": thing_id})
    return [Grant(**row) for row in rows.mappings()]


async def give(connection: AsyncConnection, values: Mapping[str, object]) -> UUID:
    grant_id: UUID = (await connection.execute(text(GIVE), values)).scalar_one()
    return grant_id


async def take_back(connection: AsyncConnection, team_id: UUID, grant_id: UUID) -> bool:
    """Return False if this team has given no such thing."""
    values = {"team_id": team_id, "grant_id": grant_id}
    return (await connection.execute(text(TAKE_BACK), values)).scalar_one_or_none() is not None


async def list_for_others(connection: AsyncConnection, team_id: UUID, thing_id: UUID, *, is_listed: bool) -> None:
    values = {"team_id": team_id, "thing_id": thing_id, "is_listed": is_listed}
    await connection.execute(text(LIST_THING), values)


async def is_kept_itself(connection: AsyncConnection, team_id: UUID, thing_id: UUID) -> bool:
    """And not only because its box is."""
    values = {"team_id": team_id, "thing_id": thing_id}
    return bool((await connection.execute(text(IS_KEPT_ITSELF), values)).scalar_one())


async def keep(connection: AsyncConnection, team_id: UUID, thing_id: UUID, *, is_kept: bool) -> None:
    await connection.execute(text(KEEP if is_kept else STOP_KEEPING), {"team_id": team_id, "thing_id": thing_id})


async def find_receiver(
    connection: AsyncConnection, kind: Receiver, team_id: UUID | None, receiver_id: UUID | None
) -> str | None:
    """Return the name. None: there is no such role, person or application in that team."""
    values = {"kind": kind, "team_id": team_id, "id": receiver_id if receiver_id is not None else team_id}
    is_there, name = (await connection.execute(text(IS_IN_TEAM), values)).one()
    return (name or "") if is_there else None


async def is_opened_for(connection: AsyncConnection, team_id: UUID, thing_id: UUID, **receiver: UUID | None) -> bool:
    """Has the owner given it? receiver: role_id, person_id or application_id. Without one: to the whole team."""
    names = ("role_id", "person_id", "application_id")
    values = {"team_id": team_id, "thing_id": thing_id, **{name: receiver.get(name) for name in names}}
    return bool((await connection.execute(text(IS_OPENED), values)).scalar_one())


async def list_teams(connection: AsyncConnection) -> list[OtherTeam]:
    """All that work, so that somebody can share a thing with one of them."""
    rows = await connection.execute(text("SELECT id, slug, name FROM control.names_of_teams()"))
    return [OtherTeam(**row) for row in rows.mappings()]
