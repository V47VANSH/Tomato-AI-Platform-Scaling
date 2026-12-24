"""What a team may spend, and its guardrails."""

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel

from control_plane.api.forms import MicroRupees, Tokens
from control_plane.api.team_access import TeamRules
from control_plane.domain.guardrails import Guardrails
from control_plane.domain.permissions import Permission
from control_plane.repositories import policies as rows
from control_plane.repositories.policies import Period
from control_plane.services import policies
from control_plane.services.visit import Visit


class Limits(BaseModel):
    limit_micro_inr: MicroRupees | None = None
    limit_tokens: Tokens | None = None


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["budgets and guardrails"])
    may_set_budgets = rules.may(Permission.BUDGETS_EDIT)

    @router.get("/budgets")
    async def list_budgets(visit: Annotated[Visit, rules.may_look]) -> list[rows.BudgetInUse]:
        """For a day, a month and all time, with what is spent. A few seconds behind the gateway."""
        return await rows.list_budgets(visit.connection, visit.team_id)

    @router.put("/budgets/{period}", status_code=204)
    async def set_budget(visit: Annotated[Visit, may_set_budgets], period: Period, form: Limits) -> None:
        await policies.set_budget(visit, period, form.limit_micro_inr, form.limit_tokens)

    @router.delete("/budgets/{period}", status_code=204)
    async def remove_budget(visit: Annotated[Visit, may_set_budgets], period: Period) -> None:
        await policies.remove_budget(visit, period)

    @router.get("/guardrails")
    async def show_guardrails(visit: Annotated[Visit, rules.may_look]) -> Guardrails:
        return await rows.read_guardrails(visit.connection, visit.team_id)

    @router.put("/guardrails", status_code=204)
    async def set_guardrails(visit: Annotated[Visit, rules.may(Permission.GUARDRAILS_EDIT)], form: Guardrails) -> None:
        await policies.set_guardrails(visit, form)

    return router
