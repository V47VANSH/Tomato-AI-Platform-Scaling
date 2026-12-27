"""Alerts that somebody comes near a budget or a limit, and the channels that hear about them."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.limits import ChannelKind, Measure


class AboutUse(BaseModel):
    """What the gateway says about a budget or a limit (gateway/internal/records/alert.go)."""

    counter: str
    period: str
    team_id: UUID | None = None  # of a budget
    limit_id: UUID | None = None
    subject: str = ""


class NewAlert(BaseModel):
    about: AboutUse
    what: Measure
    percent: int
    used: int
    limit: int


class Alert(BaseModel):
    id: UUID
    team: str  # whose budget it is, or who made the limit
    name: str  # of the limit. Empty: a budget
    subject: str  # whose use it was. Empty: that of the whole team, or of everybody together
    period: str
    what: Measure
    percent: int
    used: int
    allowed: int
    created_at: datetime


class AlertChannel(BaseModel):
    id: UUID
    name: str
    kind: ChannelKind
    host: str
    last_sent_at: datetime | None
    last_problem: str  # of the newest try. Empty: it worked


@dataclass(frozen=True)
class Target:
    """A channel with its address, which leaves the database only to be used."""

    id: UUID
    kind: ChannelKind
    address_sealed: str


@dataclass(frozen=True)
class Delivery:
    target: Target
    alert: Alert
    tries: int


ALERT_COLUMNS = """
alerts.id, control.name_of('team', alerts.team_id) AS team, alerts.name, period, what, percent, used, allowed,
alerts.created_at,
coalesce(CASE split_part(subject, ':', 1)
  WHEN 'person' THEN control.name_of('person', split_part(subject, ':', 2)::uuid)
  WHEN 'team' THEN control.name_of('team', split_part(subject, ':', 2)::uuid)
  WHEN 'application' THEN split_part(subject, ':', 3)
  WHEN 'model' THEN substr(subject, 7)
  WHEN 'provider' THEN substr(subject, 10)
  ELSE ''
END, '') AS subject
"""

LIST_ALERTS = f"""
SELECT {ALERT_COLUMNS} FROM control.alerts
WHERE :team_id IN (team_id, for_team)
ORDER BY created_at DESC LIMIT 50
"""  # noqa: S608  the columns are written in this file

# A limit that is gone needs no alert any more.
ADD_ALERT = """
WITH new_alert AS (
  INSERT INTO control.alerts
    (team_id, for_team, limit_id, name, period, subject, counter, what, percent, used, allowed)
  SELECT teams.id, nullif(cast(:for_team AS uuid), teams.id), limits.id, coalesce(limits.name, ''), :period, :subject,
    :counter, :what, :percent, :used, :allowed
  FROM (SELECT cast(:team_id AS uuid) AS team_id, cast(:limit_id AS uuid) AS limit_id) AS about
  LEFT JOIN control.limits ON limits.id = about.limit_id
  JOIN control.teams ON teams.id = coalesce(limits.team_id, about.team_id)
  ON CONFLICT DO NOTHING
  RETURNING id, team_id, for_team
)
INSERT INTO control.alert_deliveries (alert_id, channel_id)
SELECT new_alert.id, channels.id
FROM new_alert JOIN control.alert_channels AS channels ON channels.team_id IN (new_alert.team_id, new_alert.for_team)
"""

LIST_CHANNELS = """
SELECT id, name, kind, host, last_sent_at, last_problem
FROM control.alert_channels WHERE team_id = :team_id ORDER BY name
"""
ADD_CHANNEL = """
INSERT INTO control.alert_channels (team_id, name, kind, address_sealed, host)
VALUES (:team_id, :name, :kind, :address_sealed, :host) RETURNING id
"""
REMOVE_CHANNEL = "DELETE FROM control.alert_channels WHERE id = :id AND team_id = :team_id"
READ_TARGET = "SELECT id, kind, address_sealed FROM control.alert_channels WHERE id = :id AND team_id = :team_id"
NOTE_RESULT = """
UPDATE control.alert_channels
SET last_problem = :problem, last_sent_at = CASE WHEN :problem = '' THEN now() ELSE last_sent_at END
WHERE id = :id
"""

# SKIP LOCKED: a second control plane takes others, and never sends the same one at the same moment.
TAKE_DELIVERIES = f"""
SELECT {ALERT_COLUMNS}, deliveries.tries, channels.id AS channel_id, channels.kind, channels.address_sealed
FROM control.alert_deliveries AS deliveries
JOIN control.alerts ON alerts.id = deliveries.alert_id
JOIN control.alert_channels AS channels ON channels.id = deliveries.channel_id
WHERE next_try_at <= now()
ORDER BY alerts.created_at LIMIT 20
FOR UPDATE OF deliveries SKIP LOCKED
"""  # noqa: S608
END_DELIVERY = "DELETE FROM control.alert_deliveries WHERE alert_id = :alert_id AND channel_id = :channel_id"
TRY_LATER = """
UPDATE control.alert_deliveries SET tries = tries + 1, next_try_at = now() + interval '1 minute' * power(2, tries)
WHERE alert_id = :alert_id AND channel_id = :channel_id
"""


async def list_alerts(connection: AsyncConnection, team_id: UUID) -> list[Alert]:
    """The newest 50: about the team's own budgets and limits, and about what it has used of the company's."""
    rows = await connection.execute(text(LIST_ALERTS), {"team_id": team_id})
    return [Alert(**row) for row in rows.mappings()]


async def add_alert(connection: AsyncConnection, alert: NewAlert) -> None:
    """Write it down, with a line for each channel that has to hear it. The same alert again changes nothing."""
    kind, _, whose = alert.about.subject.partition(":")
    values = {
        **alert.about.model_dump(),
        "for_team": UUID(whose.partition(":")[0]) if kind in ("team", "application") else None,
        "what": alert.what,
        "percent": alert.percent,
        "used": alert.used,
        "allowed": alert.limit,
    }
    await connection.execute(text(ADD_ALERT), values)


async def list_channels(connection: AsyncConnection, team_id: UUID) -> list[AlertChannel]:
    rows = await connection.execute(text(LIST_CHANNELS), {"team_id": team_id})
    return [AlertChannel(**row) for row in rows.mappings()]


async def add_channel(connection: AsyncConnection, team_id: UUID, name: str, kind: str, sealed: str, host: str) -> UUID:
    values = {"team_id": team_id, "name": name, "kind": kind, "address_sealed": sealed, "host": host}
    channel_id: UUID = (await connection.execute(text(ADD_CHANNEL), values)).scalar_one()
    return channel_id


async def remove_channel(connection: AsyncConnection, team_id: UUID, channel_id: UUID) -> None:
    await connection.execute(text(REMOVE_CHANNEL), {"id": channel_id, "team_id": team_id})


async def read_target(connection: AsyncConnection, team_id: UUID, channel_id: UUID) -> Target | None:
    rows = await connection.execute(text(READ_TARGET), {"id": channel_id, "team_id": team_id})
    row = rows.mappings().one_or_none()
    return None if row is None else Target(**row)


async def note_result(connection: AsyncConnection, channel_id: UUID, problem: str) -> None:
    await connection.execute(text(NOTE_RESULT), {"id": channel_id, "problem": problem})


async def take_deliveries(connection: AsyncConnection) -> list[Delivery]:
    """Those whose time has come. They are ours until the transaction ends."""
    rows = await connection.execute(text(TAKE_DELIVERIES))
    return [
        Delivery(Target(row["channel_id"], row["kind"], row["address_sealed"]), Alert(**row), row["tries"])
        for row in rows.mappings()
    ]


async def end_delivery(connection: AsyncConnection, delivery: Delivery) -> None:
    await connection.execute(text(END_DELIVERY), ids_of(delivery))


async def try_later(connection: AsyncConnection, delivery: Delivery) -> None:
    await connection.execute(text(TRY_LATER), ids_of(delivery))


def ids_of(delivery: Delivery) -> dict[str, object]:
    return {"alert_id": delivery.alert.id, "channel_id": delivery.target.id}
