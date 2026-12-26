"""The routes of a team, and the models that it can put into them."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from control_plane.api.forms import Created
from control_plane.api.reports import until_now
from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.domain.reports import Span
from control_plane.domain.route_rules import Rules
from control_plane.repositories import routes as rows
from control_plane.repositories.routes import NewRoute, NewShadow, NewTarget, Strategy
from control_plane.services import routes
from control_plane.services.access import look_as
from control_plane.services.route_reports import RouteReport, show_report
from control_plane.services.visit import Visit

# "support-chat", "gpt-4.1-mini": what a caller writes as the model. No other letters, so nobody has to guess them.
RouteName = Annotated[str, StringConstraints(max_length=60, pattern=r"^[a-z0-9]+([.-][a-z0-9]+)*$")]


class TargetForm(BaseModel):
    model_id: UUID
    weight: Annotated[int, Field(ge=0, le=100)] = 1  # only "weighted" looks at it
    rules: Rules = Rules()


class ShadowForm(BaseModel):
    model_id: UUID
    percent: Annotated[int, Field(ge=1, le=100)]


class RouteForm(BaseModel):
    name: RouteName
    strategy: Strategy
    targets: Annotated[list[TargetForm], Field(min_length=1, max_length=10)]  # the first choice first

    keeps_model_s: Annotated[int, Field(ge=0, le=3600)] = 0  # a conversation stays with its model
    slow_after_ms: Annotated[int, Field(ge=0, le=60_000)] = 0  # a model that is slower goes to the end. 0: none does

    is_personal: bool = False  # answers depend on who asks, as for refunds and orders. The cache never keeps them

    shadow: ShadowForm | None = None  # gets copies of some requests, to compare it. Nobody waits for it

    def as_wish(self) -> NewRoute:
        targets = [NewTarget(target.model_id, target.weight, target.rules) for target in self.targets]
        shadow = NewShadow(self.shadow.model_id, self.shadow.percent) if self.shadow else None
        return NewRoute(
            self.name, self.strategy, self.keeps_model_s, self.slow_after_ms, self.is_personal, targets, shadow
        )


class DefaultRoute(BaseModel):
    route_id: UUID | None  # None: the one that all teams share


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["routes"])
    may_edit = rules.may(Permission.ROUTES_EDIT)

    @router.get("/models")
    async def list_models(visit: Annotated[Visit, rules.may_look]) -> list[rows.Model]:
        """Those that this team knows about, each with its newest price."""
        return await rows.list_models(visit.connection, look_as(visit))

    @router.get("/routes")
    async def list_routes(visit: Annotated[Visit, rules.may_look]) -> list[rows.Route]:
        """The team's own, those that all teams share, and those that other teams share with it."""
        return await rows.list_routes(visit.connection, look_as(visit))

    @router.post("/routes", status_code=201)
    async def create_route(visit: Annotated[Visit, may_edit], form: RouteForm) -> Created:
        return Created(id=await routes.create_route(visit, visit.team_id, form.as_wish()))

    @router.put("/routes/{route_id}", status_code=204)
    async def change_route(visit: Annotated[Visit, may_edit], route_id: UUID, form: RouteForm) -> None:
        await routes.change_route(visit, visit.team_id, route_id, form.as_wish())

    @router.delete("/routes/{route_id}", status_code=204)
    async def remove_route(visit: Annotated[Visit, may_edit], route_id: UUID) -> None:
        await routes.remove_route(visit, visit.team_id, route_id)

    @router.get("/routes/{route_id}/report")
    async def show_route_report(
        visit: Annotated[Visit, rules.may_see_usage], route_id: UUID, span: Span = "week"
    ) -> RouteReport:
        """Each model of the route with real requests, and the shadow beside the model whose copies it gets."""
        return await show_report(visit, route_id, until_now(span).begin)

    @router.put("/default-route", status_code=204)
    async def choose_default_route(visit: Annotated[Visit, may_edit], form: DefaultRoute) -> None:
        await routes.choose_default(visit, form.route_id)

    return router
