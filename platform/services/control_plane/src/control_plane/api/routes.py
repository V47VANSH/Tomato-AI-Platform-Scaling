"""The routes of a team, and the models that it can put into them."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from control_plane.api.forms import Created
from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.repositories import routes as rows
from control_plane.repositories.routes import Strategy
from control_plane.services import routes
from control_plane.services.access import look_as
from control_plane.services.routes import RouteWish
from control_plane.services.visit import Visit

# "support-chat", "gpt-4.1-mini": what a caller writes as the model. No other letters, so nobody has to guess them.
RouteName = Annotated[str, StringConstraints(max_length=60, pattern=r"^[a-z0-9]+([.-][a-z0-9]+)*$")]


class TargetForm(BaseModel):
    model_id: UUID
    weight: Annotated[int, Field(ge=0, le=100)] = 1  # only "weighted" looks at it


class RouteForm(BaseModel):
    name: RouteName
    strategy: Strategy
    targets: Annotated[list[TargetForm], Field(min_length=1, max_length=10)]  # the first choice first

    def as_wish(self) -> RouteWish:
        return RouteWish(self.name, self.strategy, [(target.model_id, target.weight) for target in self.targets])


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

    @router.put("/default-route", status_code=204)
    async def choose_default_route(visit: Annotated[Visit, may_edit], form: DefaultRoute) -> None:
        await routes.choose_default(visit, form.route_id)

    return router
