"""People sign in at tool servers with their own accounts there (docs/decisions/0055-sign-in-per-person-v1.md).

The gateway for tools talks to the other side. We keep what it gives us, sealed, and say whose it is.
"""

import secrets
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncEngine

from control_plane.domain.problems import Conflict, NotFound
from control_plane.domain.tools import SignInStep
from control_plane.repositories import tool_sign_ins as rows
from control_plane.repositories.tool_sign_ins import SignInServer
from control_plane.services.visit import Visit


class SignInGateway(Protocol):
    """See clients/tool_gateway.py."""

    async def begin_sign_in(self, url: str, state: str, client: str | None, console: str) -> SignInStep: ...

    async def finish_sign_in(self, url: str, begun: str, code: str, issuer: str) -> SignInStep: ...

    async def renew_sign_in(self, url: str, sealed: str) -> SignInStep: ...


class ToolSignIns:
    def __init__(self, gateway: SignInGateway, console: str, platform: AsyncEngine) -> None:
        """console: the address under which browsers find it. platform: for the questions of the gateway."""
        self._gateway = gateway
        self._console = console
        self._platform = platform

    async def begin(self, visit: Visit, server_id: UUID) -> str:
        """Return the address to which the browser goes now."""
        server = await find_server(visit, server_id)
        # The team is in front, because the page that people come back to is the same for all teams.
        state = f"{visit.team_id}.{secrets.token_urlsafe(32)}"
        step = await self._gateway.begin_sign_in(server.url, state, server.client, self._console)
        if step.problem:
            raise Conflict(step.problem)
        await rows.begin(visit.connection, state, server_id, visit.person.id, step.sealed)
        return step.address

    async def finish(self, visit: Visit, state: str, code: str, issuer: str) -> UUID:
        """Return the server. Only the person who began can come back."""
        begun = await rows.come_back(visit.connection, state)
        if begun is None:
            raise Conflict("You did not begin to sign in there, or more than ten minutes ago. Please begin again.")
        server_id, sealed = begun
        server = await find_server(visit, server_id)
        step = await self._gateway.finish_sign_in(server.url, sealed, code, issuer)
        if step.problem:
            raise Conflict(step.problem)
        await rows.keep(visit.connection, server_id, visit.person.id, step.sealed, step.ends_at)
        await visit.record("tool.signed_in", "tool_servers", server_id, after={"name": server.name})
        return server_id

    async def sign_out(self, visit: Visit, server_id: UUID) -> None:
        """We forget it. The gateway does so within half a minute."""
        if not await rows.forget(visit.connection, server_id, visit.person.id):
            raise NotFound("You are not signed in there.")
        await visit.record("tool.signed_out", "tool_servers", server_id, before={"signed_in": True})

    async def find_for_gateway(self, server_id: UUID, person_id: UUID) -> SignInStep:
        """One that is good for the next minutes. An empty one: this person has to sign in first."""
        nothing = SignInStep()
        async with self._platform.begin() as connection:
            kept = await rows.lock(connection, server_id, person_id)
            if kept is None:
                return nothing
            if not kept.must_be_renewed:
                return SignInStep(sealed=kept.ciphertext, ends_at=kept.ends_at)
            step = await self._gateway.renew_sign_in(kept.url, kept.ciphertext)
            if step.is_over:
                await rows.forget(connection, server_id, person_id)
                return nothing
            if step.problem:  # perhaps the next call has more luck. The old one may still be good for a minute
                return SignInStep(sealed=kept.ciphertext, ends_at=kept.ends_at)
            await rows.renew(connection, server_id, person_id, step.sealed, step.ends_at)
            return step


async def find_server(visit: Visit, server_id: UUID) -> SignInServer:
    server = await rows.read_server(visit.connection, server_id)
    if server is None:
        raise NotFound("There is no such tool server where you could sign in.")
    return server
