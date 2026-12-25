"""Skills: instructions for one kind of work, which many agents can read."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints

from control_plane.api.forms import Created, Slug
from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.repositories import skills as rows
from control_plane.services import skills
from control_plane.services.access import look_as
from control_plane.services.skills import SkillWish
from control_plane.services.visit import Visit


class SkillForm(BaseModel):
    # Every agent that has it reads this line with every question.
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50_000)]
    enabled: bool = True

    def as_wish(self) -> SkillWish:
        return SkillWish(self.description, self.content, self.enabled)


class NewSkill(SkillForm):
    name: Slug  # for a team, its own name is put in front


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}/skills", tags=["agents"])
    may_edit = rules.may(Permission.AGENTS_EDIT)

    @router.get("")
    async def list_skills(visit: Annotated[Visit, rules.may_look]) -> list[rows.Skill]:
        """Those of this team, and those of others that it knows."""
        return await rows.list_skills(visit.connection, look_as(visit))

    @router.post("", status_code=201)
    async def add_skill(visit: Annotated[Visit, may_edit], form: NewSkill) -> Created:
        return Created(id=await skills.add_skill(visit, form.name, form.as_wish()))

    @router.put("/{skill_id}", status_code=204)
    async def change_skill(visit: Annotated[Visit, may_edit], skill_id: UUID, form: SkillForm) -> None:
        """It counts from the next question of every agent that uses it."""
        await skills.change_skill(visit, skill_id, form.as_wish())

    @router.delete("/{skill_id}", status_code=204)
    async def remove_skill(visit: Annotated[Visit, may_edit], skill_id: UUID) -> None:
        await skills.remove_skill(visit, skill_id)

    return router
