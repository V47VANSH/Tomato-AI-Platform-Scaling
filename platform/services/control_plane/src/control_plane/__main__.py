"""Start the control plane:  python -m control_plane"""

import asyncio
import os

import uvicorn
from fastapi import FastAPI
from tomato_common.logs import configure_logs
from tomato_common.redaction import Redactor, find_secrets

from control_plane.apps import create_internal_app, create_public_app
from control_plane.database.connection import create_team_engine
from control_plane.settings import Settings


def main() -> None:
    # Logs come first, so that a mistake in the settings is reported cleanly as well.
    redactor = Redactor(find_secrets(os.environ))
    configure_logs("control-plane", "INFO", redactor)

    settings = Settings()
    configure_logs("control-plane", settings.log_level, redactor)
    asyncio.run(serve(settings))


async def serve(settings: Settings) -> None:
    """Run both apps in one process until it is told to stop."""
    engine = create_team_engine(settings)
    public = create_server(create_public_app(), settings.host, settings.port)
    internal = create_server(create_internal_app(engine), settings.host, settings.internal_port)
    try:
        await asyncio.gather(public.serve(), internal.serve())
    finally:
        await engine.dispose()


def create_server(app: FastAPI, host: str, port: int) -> uvicorn.Server:
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_config=None,  # keep our own log format
        access_log=False,  # it would print whole addresses; our own line for each request does not
        server_header=False,
    )
    return uvicorn.Server(config)


if __name__ == "__main__":
    main()
