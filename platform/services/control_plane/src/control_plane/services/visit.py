"""One request of a signed-in person: who they are, what they may do, and the transaction in which it happens."""

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from control_plane.domain.access import Access
from control_plane.domain.people import SignedIn
from control_plane.repositories import audit
from control_plane.repositories.audit import Actor


@dataclass(frozen=True)
class Visit:
    """Everything that one request does is one transaction, with its entries in the audit log."""

    connection: AsyncConnection
    person: SignedIn
    access: Access
    log: UUID | None  # the team whose audit log gets the entries. None: the platform's own
    traces: AsyncEngine  # the other database, with the same rights as the connection

    @property
    def team_id(self) -> UUID:
        return self.access.team_id

    @property
    def actor(self) -> Actor:
        return Actor("person", str(self.person.id))

    async def record(
        self,
        action: str,
        entity: str,
        entity_id: UUID | str,
        *,
        before: Mapping[str, object] | None = None,
        after: Mapping[str, object] | None = None,
        team: UUID | None = None,
    ) -> None:
        """before, after: None if there was, or is, nothing. team: for a change that the platform makes to a team."""
        chain = team or self.log
        await audit.record(self.connection, self.actor, action, entity, entity_id, after, team=chain, before=before)
