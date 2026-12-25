"""What is kept of the questions and answers of a team, for how long, and who may read it."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.repositories.kept import Readers
from control_plane.services import kept
from control_plane.services.kept import Kept
from control_plane.services.visit import Visit


class TextDays(BaseModel):
    text_days: Annotated[int, Field(ge=0, le=7)]  # 0: no text at all


class TextsForm(BaseModel):
    keeps_texts: bool
    text_readers: Readers


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}/kept", tags=["team"])

    @router.get("")
    async def show_what_is_kept(visit: Annotated[Visit, rules.may_look]) -> Kept:
        return await kept.show(visit)

    @router.put("", status_code=204)
    async def set_text_days(visit: Annotated[Visit, rules.may(Permission.ACCESS_MANAGE)], form: TextDays) -> None:
        """What is older cannot be read from now on, and is deleted within an hour."""
        await kept.set_days(visit, form.text_days)

    @router.put("/applications/{application_id}", status_code=204)
    async def set_texts_of_application(
        visit: Annotated[Visit, rules.may(Permission.APPLICATION_KEYS_MANAGE)], application_id: UUID, form: TextsForm
    ) -> None:
        await kept.set_application(visit, application_id, keeps_texts=form.keeps_texts, text_readers=form.text_readers)

    return router
