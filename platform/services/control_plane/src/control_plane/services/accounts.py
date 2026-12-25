"""Accounts of employees. The login service keeps the passwords, and we keep who may do what."""

import logging
from uuid import UUID

from pydantic import BaseModel

from control_plane.clients.login_service import LoginService
from control_plane.database.connection import Database
from control_plane.domain.people import Me, SignedIn, make_temporary_password
from control_plane.domain.problems import Conflict, NoAccount, NotAllowed, NotFound, Unavailable
from control_plane.repositories import people as rows
from control_plane.repositories.audit import Actor, record
from control_plane.services.visit import Visit

logger = logging.getLogger(__name__)

FIRST_SIGN_IN = Actor("service", "first sign-in")


class NewPassword(BaseModel):
    """Shown to the admin once, who tells it to the person. The person has to change it at the first sign-in."""

    person_id: UUID
    email: str
    temporary_password: str


class Accounts:
    def __init__(self, database: Database, service: LoginService | None, first_admin_email: str) -> None:
        self._database = database
        self._service = service
        self._first_admin_email = first_admin_email.strip().lower()

    @property
    def _login_service(self) -> LoginService:
        if self._service is None:
            raise Unavailable("No login service is set up.")
        return self._service

    async def open(self, who: SignedIn) -> Me:
        """The person who signed in, with their teams. The very first admin gets an account here by signing in."""
        found = await self._read(who.id)
        if found is None and who.email == self._first_admin_email:
            await self._admit_first_admin(who)
            found = await self._read(who.id)  # it may also come from another request of theirs that was quicker
        if found is None:
            raise NoAccount("You signed in, but you have no account on this platform. A platform admin can create one.")
        me, is_disabled = found
        if is_disabled:
            raise NoAccount("Your account is disabled. A platform admin can enable it again.")
        return me

    async def _read(self, person_id: UUID) -> tuple[Me, bool] | None:
        async with self._database.team.begin() as connection:
            await rows.set_identity(connection, None, person_id)
            return await rows.read_me(connection, person_id)

    async def _admit_first_admin(self, who: SignedIn) -> None:
        """Only while the Platform team has no admin, and only if strangers cannot make accounts with this address."""
        async with self._database.platform.begin() as connection:
            await rows.wait_for_turn(connection, "first admin")
            if await rows.has_platform_admin(connection):
                return
            if not await self._login_service.is_sign_up_closed():
                raise Unavailable(
                    "The first admin cannot be set up while anybody can sign up at the login service. "
                    "Switch public sign-up off there."
                )
            name = who.email.partition("@")[0]
            await rows.add_account(connection, who.id, who.email, name, must_change_password=False)
            await rows.add_platform_admin(connection, who.id)
            details: dict[str, object] = {"role": "Admin", "reason": "TOMATO_FIRST_ADMIN_EMAIL"}
            await record(connection, FIRST_SIGN_IN, "user.created", "users", who.id, details)
            await record(connection, FIRST_SIGN_IN, "member.added", "team_members", who.id, details, rows.PLATFORM_TEAM)
        logger.info("the first admin signed in")

    async def change_own_password(self, who: SignedIn, token: str, password: str) -> None:
        await self.open(who)  # refuses who has no account here
        await self._login_service.change_own_password(token, password)
        async with self._database.platform.begin() as connection:
            await rows.set_password_needed(connection, who.id, is_needed=False)
            actor = Actor("person", str(who.id))
            await record(connection, actor, "user.password_changed", "users", who.id, None)

    # For whoever manages accounts. The caller has checked that they may.

    async def create(self, visit: Visit, email: str, name: str) -> NewPassword:
        connection = visit.connection
        # Two admins may do this at the same moment, and the second one would replace the first one's password.
        await rows.wait_for_turn(connection, f"account {email}")
        if await rows.find_account(connection, email) is not None:
            raise Conflict("There is an account with this address already.")
        password = make_temporary_password()
        person_id = await self._login_service.add_account(email, password)
        await rows.add_account(connection, person_id, email, name, must_change_password=True)
        await visit.record("user.created", "users", person_id, after={"name": name})
        return NewPassword(person_id=person_id, email=email, temporary_password=password)

    async def give_new_password(self, visit: Visit, person_id: UUID) -> NewPassword:
        """For somebody who forgot it. Ends all their sessions."""
        email = await self._check_may_manage(visit, person_id)
        password = make_temporary_password()
        await rows.set_password_needed(visit.connection, person_id, is_needed=True)
        await visit.record("user.password_replaced", "users", person_id)
        await self._login_service.set_password(person_id, password)  # last, so that nothing is left to fail
        return NewPassword(person_id=person_id, email=email, temporary_password=password)

    async def disable(self, visit: Visit, person_id: UUID) -> None:
        """Counts from their next click on, and their own API keys stop within a second."""
        if person_id == visit.person.id:
            raise Conflict("You cannot disable your own account.")
        await self._check_may_manage(visit, person_id)
        if teams := await rows.list_teams_with_no_other_admin(visit.connection, person_id):
            raise Conflict(f"This person is the only admin of {', '.join(teams)}. Give somebody else that role first.")
        if await rows.set_disabled(visit.connection, person_id, is_disabled=True):
            await visit.record("user.disabled", "users", person_id)

    async def enable(self, visit: Visit, person_id: UUID) -> None:
        await self._check_may_manage(visit, person_id)
        if await rows.set_disabled(visit.connection, person_id, is_disabled=False):
            await visit.record("user.enabled", "users", person_id)

    async def _check_may_manage(self, visit: Visit, person_id: UUID) -> str:
        """Whoever sets a password can sign in with it. So nobody may do that to somebody who may do more."""
        email = await rows.read_email(visit.connection, person_id)
        if email is None:
            raise NotFound("There is no such account.")
        theirs = await rows.read_standing(visit.connection, person_id, rows.PLATFORM_TEAM)
        if theirs and set(theirs.permissions or []) - visit.access.permissions:
            raise NotAllowed("This person may do more on the platform than you, so you cannot manage their account.")
        return email
