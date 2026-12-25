"""Requests that somebody else has to decide."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.change_requests import NewEndpoint, Proposal, Status
from control_plane.repositories.people import PLATFORM_TEAM


class ChangeRequest(BaseModel):
    id: UUID
    team_id: UUID  # who asks
    team: str
    decided_in_team_id: UUID
    decided_in: str
    proposal: Proposal
    note: str  # why they need it
    requested_by: UUID
    requester: str | None  # None: they are not in this team any more
    requested_at: datetime
    status: Status
    decider: str | None  # None: nobody yet, or somebody whom this team cannot see
    decided_at: datetime | None
    reason: str | None

    @property
    def log(self) -> UUID | None:
        """The team whose audit log tells about it. None: the platform's own, because it concerns all teams."""
        return None if isinstance(self.proposal, NewEndpoint) else self.team_id


READ = """
SELECT requests.id, requests.team_id, control.name_of('team', requests.team_id) AS team, requests.decided_in_team_id,
  control.name_of('team', requests.decided_in_team_id) AS decided_in, requests.proposal, requests.note,
  requests.requested_by, requests.created_at AS requested_at, requests.status,
  -- A team cannot see the people of another one. But whoever decides has to know who is asking.
  CASE WHEN requests.kind = 'access' THEN control.name_of('person', requests.requested_by)
    ELSE askers.display_name END AS requester,
  deciders.display_name AS decider, requests.decided_at, requests.reason
FROM control.change_requests AS requests
LEFT JOIN control.users AS askers ON askers.id = requests.requested_by
LEFT JOIN control.users AS deciders ON deciders.id = requests.decided_by
"""

# What still waits comes first.
SORTED = "ORDER BY requests.status <> 'waiting', requests.id DESC LIMIT 200"

LIST_OF_TEAM = f"""{READ}
WHERE requests.team_id = :team_id OR (requests.kind = 'access' AND requests.decided_in_team_id = :team_id) {SORTED}"""
LIST_OF_ALL = f"{READ} WHERE requests.decided_in_team_id = control.platform_team() {SORTED}"
READ_ONE = f"{READ} WHERE requests.id = :request_id"

# Nothing comes back if the same thing was asked for already and still waits.
ADD = """
INSERT INTO control.change_requests (team_id, kind, subject, proposal, note, requested_by, decided_in_team_id)
VALUES (:team_id, :kind, :subject, cast(:proposal AS jsonb), :note, :requested_by, :decided_in)
ON CONFLICT (team_id, kind, subject) WHERE status = 'waiting' DO NOTHING
RETURNING id
"""

# "status = 'waiting'": if two people decide at the same moment, only the first one counts. The second waits here, and
# then finds nothing to change.
WITHDRAW = """
UPDATE control.change_requests SET status = 'withdrawn', decided_at = now()
WHERE id = :request_id AND status = 'waiting' RETURNING id
"""
DECIDE = """
UPDATE control.change_requests SET status = :status, decided_by = :decided_by, decided_at = now(), reason = :reason
WHERE id = :request_id AND status = 'waiting' RETURNING id
"""


async def list_of_team(connection: AsyncConnection, team_id: UUID) -> list[ChangeRequest]:
    """What this team asked for, and what it has to decide for others."""
    rows = await connection.execute(text(LIST_OF_TEAM), {"team_id": team_id})
    return [ChangeRequest(**row) for row in rows.mappings()]


async def list_of_all_teams(connection: AsyncConnection) -> list[ChangeRequest]:
    """What the Platform team has to decide."""
    return [ChangeRequest(**row) for row in (await connection.execute(text(LIST_OF_ALL))).mappings()]


async def read_request(connection: AsyncConnection, request_id: UUID) -> ChangeRequest | None:
    row = (await connection.execute(text(READ_ONE), {"request_id": request_id})).mappings().one_or_none()
    return None if row is None else ChangeRequest(**row)


async def add_request(
    connection: AsyncConnection,
    team_id: UUID,
    requested_by: UUID,
    proposal: Proposal,
    note: str,
    *,
    decided_in: UUID = PLATFORM_TEAM,
) -> UUID | None:
    """Return None if the same thing was asked for already and nobody has decided yet. decided_in: a team."""
    values = {
        "team_id": team_id,
        "kind": proposal.kind,
        "subject": proposal.subject,
        "proposal": proposal.model_dump_json(),
        "note": note,
        "requested_by": requested_by,
        "decided_in": decided_in,
    }
    request_id: UUID | None = (await connection.execute(text(ADD), values)).scalar_one_or_none()
    return request_id


async def withdraw(connection: AsyncConnection, request_id: UUID) -> bool:
    """Return False if it was not waiting any more."""
    return (await connection.execute(text(WITHDRAW), {"request_id": request_id})).scalar_one_or_none() is not None


async def decide(
    connection: AsyncConnection, request_id: UUID, decided_by: UUID, *, is_approved: bool, reason: str | None
) -> bool:
    """Return False if it was not waiting any more."""
    status = "approved" if is_approved else "refused"
    values = {"request_id": request_id, "status": status, "decided_by": decided_by, "reason": reason}
    return (await connection.execute(text(DECIDE), values)).scalar_one_or_none() is not None
