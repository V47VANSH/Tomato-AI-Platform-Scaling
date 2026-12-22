"""The two faces of the control plane.

They are separate apps on separate ports, so an internal address can never be reached through the public one by mistake.
"""

from fastapi import FastAPI
from tomato_common.web import add_metrics_page, create_app


def create_public_app() -> FastAPI:
    """The console's API."""
    return create_app("Tomato control plane")


def create_internal_app() -> FastAPI:
    """For our own services and monitoring only."""
    app = create_app("Tomato control plane, internal")
    add_metrics_page(app)
    return app
