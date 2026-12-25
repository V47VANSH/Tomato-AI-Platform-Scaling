"""Refunds for customers: what agents have made, and what waits for a person."""

from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints, model_validator

from control_plane.api.person_access import PersonAccess
from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.domain.refunds import RefundRules
from control_plane.repositories import refunds as rows
from control_plane.services import refunds
from control_plane.services.visit import Visit


class RefundsOfTeam(BaseModel):
    rules: RefundRules | None  # None: this team serves no customers
    refunds: list[rows.Refund]


class RefundDecision(BaseModel):
    is_approved: bool
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""  # the customer reads it

    @model_validator(mode="after")
    def says_why_not(self) -> Self:
        if not self.is_approved and not self.note:
            raise ValueError("Please say why not. The customer reads it.")
        return self


def create_router(rules: TeamRules, access: PersonAccess) -> APIRouter:
    router = APIRouter(tags=["refunds"])
    may_decide = rules.may(Permission.REFUNDS_APPROVE)
    may_allow = access.on_platform(Permission.PLATFORM_BUDGET_CAPS_MANAGE)

    @router.get("/api/teams/{team_id}/refunds")
    async def list_refunds(visit: Annotated[Visit, may_decide]) -> RefundsOfTeam:
        return RefundsOfTeam(
            rules=await rows.read_rules(visit.connection, visit.team_id),
            refunds=await rows.list_refunds(visit.connection, visit.team_id),
        )

    @router.put("/api/teams/{team_id}/refunds/{refund_id}", status_code=204)
    async def decide_about_refund(visit: Annotated[Visit, may_decide], refund_id: UUID, form: RefundDecision) -> None:
        await refunds.decide(visit, refund_id, is_approved=form.is_approved, note=form.note)

    @router.put("/api/platform/teams/{team_id}/refund-rules", status_code=204)
    async def set_refund_rules(visit: Annotated[Visit, may_allow], team_id: UUID, form: RefundRules) -> None:
        await refunds.set_rules(visit, team_id, form)

    @router.delete("/api/platform/teams/{team_id}/refund-rules", status_code=204)
    async def remove_refund_rules(visit: Annotated[Visit, may_allow], team_id: UUID) -> None:
        await refunds.set_rules(visit, team_id, None)

    return router
