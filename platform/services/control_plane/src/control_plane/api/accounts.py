"""Accounts of employees, for the Platform team."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints

from control_plane.api.person_access import PersonAccess, Visit
from control_plane.domain.permissions import Permission
from control_plane.repositories import people as rows
from control_plane.services.accounts import Accounts, NewPassword

# "asha.k@tomato.example". The login service looks more closely.
Email = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class NewAccount(BaseModel):
    email: Email
    name: Name


def create_router(access: PersonAccess, accounts: Accounts) -> APIRouter:
    router = APIRouter(prefix="/api/platform/accounts", tags=["accounts"])
    may_look = access.on_platform(Permission.PLATFORM_SETTINGS_READ)
    may_manage = access.on_platform(Permission.PLATFORM_PEOPLE_MANAGE)

    @router.get("")
    async def list_accounts(visit: Annotated[Visit, may_look]) -> list[rows.Account]:
        return await rows.list_accounts(visit.connection)

    @router.post("", status_code=201)
    async def create_account(visit: Annotated[Visit, may_manage], wish: NewAccount) -> NewPassword:
        return await accounts.create(visit.connection, visit.actor, wish.email, wish.name)

    @router.post("/{person_id}/new-password")
    async def give_new_password(visit: Annotated[Visit, may_manage], person_id: UUID) -> NewPassword:
        return await accounts.give_new_password(visit.connection, visit.actor, visit.access, person_id)

    @router.post("/{person_id}/disable", status_code=204)
    async def disable_account(visit: Annotated[Visit, may_manage], person_id: UUID) -> None:
        await accounts.disable(visit.connection, visit.actor, visit.access, person_id)

    @router.post("/{person_id}/enable", status_code=204)
    async def enable_account(visit: Annotated[Visit, may_manage], person_id: UUID) -> None:
        await accounts.enable(visit.connection, visit.actor, visit.access, person_id)

    return router
