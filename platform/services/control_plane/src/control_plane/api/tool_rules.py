"""Calls of tools that wait for a person, and the rules that make them wait."""

from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints, model_validator

from control_plane.api.forms import Created, Name
from control_plane.api.service_access import ServiceAccess
from control_plane.api.team_access import TeamRules
from control_plane.domain.checks import Conditions, Covers
from control_plane.domain.permissions import Permission
from control_plane.domain.tool_rules import ArgumentCondition, AskedCall, CallAnswer, Outcome, ToolPattern
from control_plane.domain.tools import Effect
from control_plane.repositories import tool_rules as rows
from control_plane.repositories.tool_rules import NewToolRule
from control_plane.services import tool_rules
from control_plane.services.tool_rules import WaitingCalls
from control_plane.services.visit import Visit


class ToolRuleForm(BaseModel):
    name: Name
    covers: Covers = "own"  # the others are for the Platform team
    chosen_teams: Annotated[list[UUID], Field(max_length=200)] = []
    outcome: Outcome = "ask"
    tools: Annotated[list[ToolPattern], Field(max_length=100)] = []  # none: all
    effects: Annotated[list[Effect], Field(max_length=4)] = []  # none: whatever it does
    arguments: Annotated[list[ArgumentCondition], Field(max_length=10)] = []  # all of them must hold
    only_for: Conditions = []  # all of them must hold
    exceptions: Conditions = []  # one of them is enough

    def as_wish(self) -> NewToolRule:
        return NewToolRule(**{name: getattr(self, name) for name in type(self).model_fields})


class ToolRulesOfTeam(BaseModel):
    own: list[rows.ToolRule]
    companys: list[rows.CompanyToolRule]  # that count for this team, and that it cannot change


class CallDecision(BaseModel):
    is_approved: bool
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""  # the model reads it

    @model_validator(mode="after")
    def says_why_not(self) -> Self:
        if not self.is_approved and not self.reason:
            raise ValueError("Please say why not. The model reads it and can then do something else.")
        return self


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["tool approvals"])
    may_edit = rules.may(Permission.GUARDRAILS_EDIT)

    @router.get("/tool-rules")
    async def list_tool_rules(visit: Annotated[Visit, rules.may_look]) -> ToolRulesOfTeam:
        return ToolRulesOfTeam(
            own=await rows.list_rules(visit.connection, visit.team_id),
            companys=await rows.list_company_rules(visit.connection, visit.team_id),
        )

    @router.post("/tool-rules", status_code=201)
    async def create_tool_rule(visit: Annotated[Visit, may_edit], form: ToolRuleForm) -> Created:
        """A rule can only make things stricter. One for other teams also needs platform.guardrails.manage."""
        return Created(id=await tool_rules.create_rule(visit, form.as_wish()))

    @router.put("/tool-rules/{rule_id}", status_code=204)
    async def change_tool_rule(visit: Annotated[Visit, may_edit], rule_id: UUID, form: ToolRuleForm) -> None:
        await tool_rules.change_rule(visit, rule_id, form.as_wish())

    @router.delete("/tool-rules/{rule_id}", status_code=204)
    async def remove_tool_rule(visit: Annotated[Visit, may_edit], rule_id: UUID) -> None:
        await tool_rules.remove_rule(visit, rule_id)

    @router.get("/tool-calls")
    async def list_tool_calls(visit: Annotated[Visit, rules.may_belong]) -> list[rows.WaitingCall]:
        """The calls that needed a person, those that wait first. Who does not decide sees only their own."""
        sees_all = visit.access.allows(Permission.TOOL_CALLS_APPROVE)
        return await rows.list_calls(visit.connection, visit.team_id, visit.person.id, sees_all=sees_all)

    @router.put("/tool-calls/{call_id}", status_code=204)
    async def decide_about_tool_call(
        visit: Annotated[Visit, rules.may(Permission.TOOL_CALLS_APPROVE)], call_id: UUID, form: CallDecision
    ) -> None:
        """An approval counts once, for exactly these values, within a day."""
        await tool_rules.decide(visit, call_id, is_approved=form.is_approved, reason=form.reason)

    return router


def create_internal_router(calls: WaitingCalls, access: ServiceAccess) -> APIRouter:
    router = APIRouter(dependencies=[Depends(access.only("gateway"))])

    @router.post("/internal/tool-calls")
    async def ask_about_tool_call(call: AskedCall) -> CallAnswer:
        """May this call go now? If nobody has decided yet, it waits from now on."""
        return await calls.ask(call)

    return router
