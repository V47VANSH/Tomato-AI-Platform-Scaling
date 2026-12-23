"""The two faces of the control plane.

They are separate apps on separate ports, so an internal address can never be reached through the public one by mistake.
"""

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from tomato_common.web import add_metrics_page, create_app

from control_plane.api import eval_hook, settings_for_gateways
from control_plane.api.service_access import ServiceAccess
from control_plane.database.connection import Database, is_database_ready
from control_plane.services.eval_teams import EvalTeams
from control_plane.services.gateway_settings import GatewaySettings


def create_public_app() -> FastAPI:
    """The console's API."""
    return create_app("Tomato control plane")


def create_internal_app(
    database: Database, access: ServiceAccess, settings: GatewaySettings, eval_teams: EvalTeams | None = None
) -> FastAPI:
    """For our own services and monitoring only. Without eval_teams, the address of the test hook does not exist."""
    app = create_app("Tomato control plane, internal")
    add_metrics_page(app)

    # "Ready" is not "healthy". Without its database this service is healthy, since a restart would not help, but it is
    # not ready, so nobody should send it work.
    async def say_ready() -> JSONResponse:
        if await is_database_ready(database):
            return JSONResponse({"status": "ready"})
        return JSONResponse({"status": "not ready"}, status_code=503)

    app.add_api_route("/ready", say_ready, methods=["GET"])
    app.include_router(settings_for_gateways.create_router(settings, access))
    if eval_teams is not None:
        app.include_router(eval_hook.create_router(eval_teams, access))
    return app
