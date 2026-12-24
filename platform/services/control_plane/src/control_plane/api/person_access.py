"""Who is asking, and may they? Every address of the console names here what it needs.

    visit: Annotated[Visit, access.in_team(Permission.BUDGETS_EDIT)]

There are three kinds of address. "signed_in" needs only a login, "in_team" a permission in the team of the address, and
"on_platform" a permission in the Platform team. An address that names none of them stops the start of the service.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

from fastapi import FastAPI, Request, params
from fastapi.routing import RouteContext, iter_route_contexts
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from control_plane.database.connection import Database
from control_plane.domain.access import Access
from control_plane.domain.people import SignedIn
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import NoAccount, NotFound, PasswordChangeNeeded
from control_plane.repositories import people as rows
from control_plane.repositories.audit import Actor
from control_plane.repositories.people import PLATFORM_TEAM
from control_plane.services.login import Login


@dataclass(frozen=True)
class Visit:
    """One request of a signed-in person in one team. Everything it does is one transaction."""

    connection: AsyncConnection
    person: SignedIn
    access: Access

    @property
    def team_id(self) -> UUID:
        return self.access.team_id

    @property
    def actor(self) -> Actor:
        return Actor("person", str(self.person.id))


class Rule:
    """What one address needs. FastAPI calls it before the code of the address."""

    def __init__(self, database: Database, login: Login) -> None:
        self._database = database
        self._login = login

    async def _identify(self, request: Request) -> SignedIn:
        person = await self._login.identify(request.headers.get("Authorization", ""))
        request.state.person = str(person.id)  # for the log, if they are refused
        return person

    @asynccontextmanager
    async def _open(self, engine: AsyncEngine, person: SignedIn, team_id: UUID) -> AsyncIterator[AsyncConnection]:
        """A transaction in which the database knows who is asking, and in which team."""
        async with engine.begin() as connection:
            await rows.set_identity(connection, team_id, person.id)
            yield connection


class SignedInRule(Rule):
    async def __call__(self, request: Request) -> SignedIn:
        return await self._identify(request)


class TeamRule(Rule):
    def __init__(
        self, database: Database, login: Login, permission: Permission | None, platform: Permission | None
    ) -> None:
        super().__init__(database, login)
        self.permission = permission  # None: every member may
        self.platform = platform  # with this one, people of the Platform team may look at every team

    async def __call__(self, request: Request, team_id: UUID) -> AsyncIterator[Visit]:
        person = await self._identify(request)
        async with self._open(self._database.team, person, team_id) as connection:
            own = await read_access(connection, person, team_id)
            if own and (self.permission is None or own.allows(self.permission)):
                yield Visit(connection, person, own)
                return
        if self.platform is not None:
            async with self._open(self._database.platform, person, team_id) as connection:
                platform = await read_access(connection, person, PLATFORM_TEAM)
                if platform and platform.allows(self.platform) and await rows.is_team(connection, team_id):
                    yield Visit(connection, person, Access(team_id, frozenset()))  # they only look
                    return
        if own is None:
            raise NotFound("There is no such team, or you do not belong to it.")
        assert self.permission is not None  # noqa: S101  without one, every member was let in above
        own.check(self.permission)


class PlatformRule(Rule):
    def __init__(self, database: Database, login: Login, permission: Permission) -> None:
        super().__init__(database, login)
        self.permission = permission

    async def __call__(self, request: Request) -> AsyncIterator[Visit]:
        person = await self._identify(request)
        async with self._open(self._database.platform, person, PLATFORM_TEAM) as connection:
            access = await read_access(connection, person, PLATFORM_TEAM)
            if access is None:
                raise NotFound("This page is only for the Platform team.")
            access.check(self.permission)
            yield Visit(connection, person, access)


async def read_access(connection: AsyncConnection, person: SignedIn, team_id: UUID) -> Access | None:
    """What this person may do in this team right now, or None if they do not belong to it."""
    standing = await rows.read_standing(connection, person.id, team_id)
    if standing is None:
        raise NoAccount("You signed in, but you have no account on this platform. A platform admin can create one.")
    if standing.is_disabled:
        raise NoAccount("Your account is disabled. A platform admin can enable it again.")
    if standing.must_change_password:
        raise PasswordChangeNeeded("Please choose a password of your own first.")
    return None if standing.permissions is None else Access(team_id, frozenset(standing.permissions))


class PersonAccess:
    """Makes the rules.

    scope="function" means: what an address changed is saved before the answer leaves. If it cannot be saved, the answer
    is an error, and never a "done" that is not true.
    """

    def __init__(self, database: Database, login: Login) -> None:
        self._database = database
        self._login = login

    def signed_in(self) -> params.Depends:
        return params.Depends(SignedInRule(self._database, self._login))

    def in_team(self, permission: Permission | None, platform: Permission | None = None) -> params.Depends:
        return params.Depends(TeamRule(self._database, self._login, permission, platform), scope="function")

    def on_platform(self, permission: Permission) -> params.Depends:
        return params.Depends(PlatformRule(self._database, self._login, permission), scope="function")


@dataclass(frozen=True)
class Address:
    method: str
    path: str
    rule: Rule | None  # None: somebody forgot it


def list_addresses(app: FastAPI) -> list[Address]:
    """Every address of the console's API. Not from app.routes: the addresses of an included router are not in there."""
    found = []
    for route in iter_route_contexts(app.routes):
        if route.path and route.path.startswith("/api/"):
            found += [Address(method, route.path, find_rule(route)) for method in sorted(route.methods or ())]
    return found


def find_rule(route: RouteContext) -> Rule | None:
    calls: list[object] = [dependency.call for dependency in route.dependant.dependencies]
    rules = [call for call in calls if isinstance(call, Rule)]
    return rules[0] if len(rules) == 1 else None


def check_every_address_has_a_rule(app: FastAPI) -> None:
    """One forgotten rule would open an address to everybody. So the service does not even start with it."""
    addresses = list_addresses(app)
    if not addresses:
        raise RuntimeError("no address was found, so nothing was checked")
    for address in addresses:
        if address.rule is None:
            raise RuntimeError(f"{address.method} {address.path} does not say who may use it")
