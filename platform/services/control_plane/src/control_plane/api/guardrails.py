"""Groups of checks, and the policies that say when they run."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from control_plane.api.forms import Created, Name, Slug
from control_plane.api.team_access import TeamRules
from control_plane.domain.checks import Conditions, Covers, GuardrailCheck, Place
from control_plane.domain.permissions import Permission
from control_plane.repositories import guardrails as rows
from control_plane.repositories.guardrails import NewGroup, NewPolicy
from control_plane.services import guardrails
from control_plane.services.visit import Visit


class GroupForm(BaseModel):
    name: Slug
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    checks: Annotated[list[GuardrailCheck], Field(min_length=1, max_length=20)]

    def as_wish(self) -> NewGroup:
        return NewGroup(self.name, self.description, self.checks)


class PolicyForm(BaseModel):
    name: Name
    group_id: UUID
    covers: Covers = "own"  # the others are for the Platform team
    chosen_teams: Annotated[list[UUID], Field(max_length=200)] = []
    places: Annotated[list[Place], Field(min_length=1, max_length=5)]
    is_on: bool = True
    only_watches: bool = False
    only_for: Conditions = []  # all of them must hold
    exceptions: Conditions = []  # one of them is enough
    message: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""

    def as_wish(self) -> NewPolicy:
        return NewPolicy(**{name: getattr(self, name) for name in type(self).model_fields})


class Policies(BaseModel):
    own: list[rows.Policy]
    companys: list[rows.CompanyPolicy]  # that count for this team, and that it cannot change


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["guardrails"])
    may_edit = rules.may(Permission.GUARDRAILS_EDIT)

    @router.get("/guardrail-groups")
    async def list_groups(visit: Annotated[Visit, rules.may_look]) -> list[rows.GuardrailGroup]:
        """The team's own, and those that other teams share with it."""
        return await rows.list_groups(visit.connection, visit.team_id)

    @router.post("/guardrail-groups", status_code=201)
    async def create_group(visit: Annotated[Visit, may_edit], form: GroupForm) -> Created:
        return Created(id=await guardrails.create_group(visit, form.as_wish()))

    @router.put("/guardrail-groups/{group_id}", status_code=204)
    async def change_group(visit: Annotated[Visit, may_edit], group_id: UUID, form: GroupForm) -> None:
        await guardrails.change_group(visit, group_id, form.as_wish())

    @router.delete("/guardrail-groups/{group_id}", status_code=204)
    async def remove_group(visit: Annotated[Visit, may_edit], group_id: UUID) -> None:
        await guardrails.remove_group(visit, group_id)

    @router.get("/policies")
    async def list_policies(visit: Annotated[Visit, rules.may_look]) -> Policies:
        own = await rows.list_policies(visit.connection, visit.team_id)
        companys = await rows.list_company_policies(visit.connection, visit.team_id)
        return Policies(own=own, companys=companys)

    @router.post("/policies", status_code=201)
    async def create_policy(visit: Annotated[Visit, may_edit], form: PolicyForm) -> Created:
        """A policy for other teams also needs platform.guardrails.manage."""
        return Created(id=await guardrails.create_policy(visit, form.as_wish()))

    @router.put("/policies/{policy_id}", status_code=204)
    async def change_policy(visit: Annotated[Visit, may_edit], policy_id: UUID, form: PolicyForm) -> None:
        await guardrails.change_policy(visit, policy_id, form.as_wish())

    @router.delete("/policies/{policy_id}", status_code=204)
    async def remove_policy(visit: Annotated[Visit, may_edit], policy_id: UUID) -> None:
        await guardrails.remove_policy(visit, policy_id)

    return router
