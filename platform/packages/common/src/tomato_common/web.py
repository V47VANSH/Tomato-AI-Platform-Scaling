"""The frame of every HTTP service: each request gets an id, a log line and a place in the metrics."""

import logging
import time
from collections.abc import Awaitable, Callable

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from tomato_common.metrics import count_request
from tomato_common.tracing import choose_trace_id, current_trace_id

logger = logging.getLogger(__name__)

# Machines call these every few seconds. Their log lines would bury everything else.
QUIET_ROUTES = ["GET /health", "GET /ready", "GET /metrics"]

# Longer than any caller of ours keeps an idle connection: the proxy keeps it two minutes. The caller must be the one
# who hangs up. If we do, its next question may already be on the way, and is lost.
IDLE_CONNECTION_SECONDS = 150


def create_server(app: FastAPI, host: str, port: int) -> uvicorn.Server:
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        timeout_keep_alive=IDLE_CONNECTION_SECONDS,
        log_config=None,  # keep our own log format
        access_log=False,  # it would print whole addresses; our own line for each request does not
        server_header=False,
    )
    return uvicorn.Server(config)


def create_app(title: str) -> FastAPI:
    """Create an app that follows every request and answers a health check."""
    # The description of the API is generated from the code when it is needed, and not offered to every caller.
    app = FastAPI(title=title, openapi_url=None)
    app.middleware("http")(follow_request)
    app.add_api_route("/health", say_healthy, methods=["GET"])
    return app


def add_metrics_page(app: FastAPI) -> None:
    app.add_api_route("/metrics", show_metrics, methods=["GET"])


async def say_healthy() -> dict[str, str]:
    """The process runs and can answer. It says nothing about the database: a restart would not repair that."""
    return {"status": "ok"}


async def show_metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


async def follow_request(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Runs around every request: gives it an id, then logs and counts the result."""
    trace_id = choose_trace_id(request.headers.get("traceparent"))
    current_trace_id.set(trace_id)
    started_at = time.perf_counter()

    try:
        response = await call_next(request)
    except Exception:
        # The caller learns only the id. The details are in the log, under the same id.
        logger.exception("a request failed")
        response = JSONResponse({"detail": "Internal error", "trace_id": trace_id}, status_code=500)

    seconds = time.perf_counter() - started_at
    route = describe_route(request)
    count_request(route, response.status_code, seconds)

    level = logging.DEBUG if route in QUIET_ROUTES else logging.INFO
    fields = {"route": route, "status": response.status_code, "duration_ms": round(seconds * 1000, 1)}
    logger.log(level, "a request was answered", extra=fields)

    response.headers["X-Trace-Id"] = trace_id
    return response


def describe_route(request: Request) -> str:
    """Return the pattern of the address, such as "GET /teams/{team_id}".

    The address itself would put ids, and whatever a caller types, into logs and metrics.
    """
    route = request.scope.get("route")
    if route is None:
        return "unknown address"
    return f"{request.method} {route.path}"
