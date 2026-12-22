"""The two faces of the control plane.

They are separate apps on separate ports, so an internal address can never be reached through the public one by mistake.
"""

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncEngine
from tomato_common.web import add_metrics_page, create_app

from control_plane.database.connection import is_database_ready


def create_public_app() -> FastAPI:
    """The console's API."""
    return create_app("Tomato control plane")


def create_internal_app(engine: AsyncEngine) -> FastAPI:
    """For our own services and monitoring only."""
    app = create_app("Tomato control plane, internal")
    add_metrics_page(app)

    # "Ready" is not "healthy". Without its database this service is healthy, since a restart would not help, but it is
    # not ready, so nobody should send it work.
    async def say_ready() -> JSONResponse:
        if await is_database_ready(engine):
            return JSONResponse({"status": "ready"})
        return JSONResponse({"status": "not ready"}, status_code=503)

    app.add_api_route("/ready", say_ready, methods=["GET"])
    return app
