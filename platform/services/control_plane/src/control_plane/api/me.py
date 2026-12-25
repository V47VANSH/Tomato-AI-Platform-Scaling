"""The person who is signed in."""

from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, SecretStr

from control_plane.api.person_access import PersonAccess
from control_plane.domain.people import Me, SignedIn
from control_plane.services.accounts import Accounts


class OwnPassword(BaseModel):
    # Long rather than complicated: length is what stops guessing. The login service reads at most 72 letters.
    password: SecretStr = Field(min_length=12, max_length=72)


def create_router(access: PersonAccess, accounts: Accounts) -> APIRouter:
    router = APIRouter(prefix="/api/me", tags=["me"])

    @router.get("")
    async def show_me(person: Annotated[SignedIn, access.signed_in()]) -> Me:
        """Who I am, and the teams I can choose from."""
        return await accounts.open(person)

    @router.post("/password", status_code=204)
    async def change_password(
        person: Annotated[SignedIn, access.signed_in()], wish: OwnPassword, request: Request
    ) -> None:
        """The only thing that somebody with a temporary password can do."""
        token = request.headers["Authorization"].partition(" ")[2]
        await accounts.change_own_password(person, token, wish.password.get_secret_value())

    @router.post("/sign-out", status_code=204)
    async def sign_out(person: Annotated[SignedIn, access.signed_in()]) -> None:
        """From now on nobody can use this session, also not with a copy of it."""
        await accounts.sign_out(person)

    return router
