"""Prompts that are written once and used by name: versions, labels and releases."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from control_plane.api.forms import Created, Slug, Words
from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.domain.prompts import Label, PromptText, VariableName
from control_plane.repositories import prompts as rows
from control_plane.services import prompts
from control_plane.services.access import look_as
from control_plane.services.prompts import PromptInside
from control_plane.services.visit import Visit

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
UsualValue = Annotated[str, StringConstraints(max_length=5000)]


class PromptForm(BaseModel):
    description: ShortText = ""


class NewPrompt(PromptForm):
    name: Slug  # for a team, its own name is put in front


class PromptVersionForm(PromptText):
    # What a variable of the text is if a caller does not say it. A variable without one has to be said.
    usual: Annotated[dict[VariableName, UsualValue], Field(max_length=100)] = {}
    note: ShortText = ""  # what is new


class ChosenVersion(BaseModel):
    version_id: UUID


class ReleaseWish(ChosenVersion):
    note: Words  # why. Whoever approves it reads this


class Released(BaseModel):
    request_id: UUID | None  # of what a second person has to approve. None: it is in production now


class ReleaseRule(BaseModel):
    needs_approval: bool


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["prompts"])
    may_edit = rules.may(Permission.PROMPTS_EDIT)

    @router.get("/prompts")
    async def list_prompts(visit: Annotated[Visit, rules.may_look]) -> list[rows.Prompt]:
        """Those of this team, and those of others that it knows."""
        return await rows.list_prompts(visit.connection, look_as(visit))

    @router.post("/prompts", status_code=201)
    async def add_prompt(visit: Annotated[Visit, may_edit], form: NewPrompt) -> Created:
        return Created(id=await prompts.add_prompt(visit, form.name, form.description))

    @router.get("/prompts/{prompt_id}")
    async def show_prompt(visit: Annotated[Visit, rules.may_belong], prompt_id: UUID) -> PromptInside:
        return await prompts.look_inside(visit, prompt_id)

    @router.put("/prompts/{prompt_id}", status_code=204)
    async def change_prompt(visit: Annotated[Visit, may_edit], prompt_id: UUID, form: PromptForm) -> None:
        await prompts.change_prompt(visit, prompt_id, form.description)

    @router.delete("/prompts/{prompt_id}", status_code=204)
    async def remove_prompt(visit: Annotated[Visit, may_edit], prompt_id: UUID) -> None:
        """One that is in production needs the right to release too."""
        await prompts.remove_prompt(visit, prompt_id)

    @router.post("/prompts/{prompt_id}/versions", status_code=201)
    async def add_prompt_version(
        visit: Annotated[Visit, may_edit], prompt_id: UUID, form: PromptVersionForm
    ) -> Created:
        text = PromptText(**form.model_dump(exclude={"usual", "note"}))
        return Created(id=await prompts.add_version(visit, prompt_id, text, form.usual, form.note))

    @router.put("/prompts/{prompt_id}/labels/{label}", status_code=204)
    async def set_prompt_label(
        visit: Annotated[Visit, may_edit], prompt_id: UUID, label: Label, form: ChosenVersion
    ) -> None:
        """Every label but "production", such as "staging"."""
        await prompts.set_label(visit, prompt_id, label, form.version_id)

    @router.delete("/prompts/{prompt_id}/labels/{label}", status_code=204)
    async def remove_prompt_label(visit: Annotated[Visit, may_edit], prompt_id: UUID, label: Label) -> None:
        await prompts.remove_label(visit, prompt_id, label)

    @router.post("/prompts/{prompt_id}/releases", status_code=201)
    async def release_prompt(
        visit: Annotated[Visit, rules.may(Permission.RELEASES_PUBLISH)], prompt_id: UUID, form: ReleaseWish
    ) -> Released:
        """Also an older version, to go back."""
        return Released(request_id=await prompts.release(visit, prompt_id, form.version_id, form.note))

    @router.put("/release-rule", status_code=204)
    async def set_release_rule(visit: Annotated[Visit, rules.may(Permission.ACCESS_MANAGE)], form: ReleaseRule) -> None:
        await prompts.set_release_rule(visit, needs_approval=form.needs_approval)

    return router
