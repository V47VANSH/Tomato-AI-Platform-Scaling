"""Which model of a route does best, with real requests (docs/decisions/0069)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from control_plane.domain.problems import NotFound
from control_plane.repositories import opinions
from control_plane.repositories import route_reports as rows
from control_plane.repositories import routes as route_rows
from control_plane.repositories.opinions import OpinionsOfAModel
from control_plane.repositories.route_reports import Comparison, Pair, Share
from control_plane.repositories.routes import Route
from control_plane.services.access import look_as
from control_plane.services.reports import open_traces
from control_plane.services.visit import Visit


class RouteReport(BaseModel):
    route: Route
    begin: datetime
    shares: list[Share]  # each model that was asked first at least once
    comparisons: list[Comparison]  # with the shadow. A route that has changed can have several
    pairs: list[Pair]  # the newest
    opinions: list[OpinionsOfAModel]  # what people of the team thought of the answers


async def show_report(visit: Visit, route_id: UUID, begin: datetime) -> RouteReport:
    """About the requests of the visited team, and those of no other, also if all teams share the route."""
    routes = await route_rows.list_routes(visit.connection, look_as(visit))
    route = next((route for route in routes if route.id == route_id), None)
    if route is None or route.owner is not None:  # a route of another team has another name in our traces
        raise NotFound("Your team has no such virtual model.")
    async with open_traces(visit) as traces:
        shares = await rows.read_shares(traces, visit.team_id, route.name, begin)
        comparisons = await rows.read_comparisons(traces, visit.team_id, route.name, begin)
        pairs = await rows.read_pairs(traces, visit.team_id, route.name, begin)
    return RouteReport(
        route=route,
        begin=begin,
        shares=shares,
        comparisons=comparisons,
        pairs=pairs,
        opinions=await opinions.read_by_model(visit.connection, begin, [visit.team_id], route.name),
    )
