"""What people thought of the answers: good or bad, and why."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter

from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Invalid
from control_plane.domain.reports import Span, choose_window
from control_plane.repositories import opinions
from control_plane.repositories.opinions import Opinion, OpinionsOfAModel, OpinionsOfARequest
from control_plane.services import reports
from control_plane.services.visit import Visit


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["reports"])
    may_judge = rules.may(Permission.USAGE_READ)

    @router.get("/opinions")
    async def show_opinions(
        visit: Annotated[Visit, rules.may_see_usage], span: Span = "month"
    ) -> list[OpinionsOfAModel]:
        """How often people liked the answers of each model."""
        begin = choose_window(span, datetime.now(UTC)).begin
        return await opinions.read_by_model(visit.connection, begin, [visit.team_id])

    @router.get("/requests/{request_id}/opinions")
    async def show_opinions_of_request(
        visit: Annotated[Visit, rules.may_see_usage], request_id: UUID
    ) -> OpinionsOfARequest:
        return await opinions.read_of_request(visit.connection, visit.team_id, request_id, visit.person.id)

    @router.put("/requests/{request_id}/opinion", status_code=204)
    async def judge(visit: Annotated[Visit, may_judge], request_id: UUID, form: Opinion) -> None:
        """A second time replaces the first."""
        if form.is_good and form.reason:
            raise Invalid("A reason is only for an answer that was not good.")
        trace = await reports.show_request(visit, request_id)
        if trace.kind == "tool":
            raise Invalid("This was a call of a tool. Only answers of models can be judged.")
        await opinions.save(visit.connection, trace, visit.person.id, form)
        await visit.record("message.judged", "traces", request_id, after=form.model_dump())

    @router.delete("/requests/{request_id}/opinion", status_code=204)
    async def take_back(visit: Annotated[Visit, may_judge], request_id: UUID) -> None:
        if await opinions.remove(visit.connection, visit.team_id, request_id, visit.person.id):
            await visit.record("message.judgement_removed", "traces", request_id)

    return router
