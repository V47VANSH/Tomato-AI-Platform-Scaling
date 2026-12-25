"""Start the eval runner:  python -m eval_runner"""

import asyncio
import os

import httpx2
import uvicorn
from tomato_common.logs import configure_logs
from tomato_common.redaction import Redactor, find_secrets
from tomato_common.web import add_metrics_page, create_app

from eval_runner.gateway import LONGEST_ANSWER_SECONDS, Gateway, Passes
from eval_runner.runner import Runner
from eval_runner.settings import Settings
from eval_runner.storage import connect


def main() -> None:
    redactor = Redactor(find_secrets(os.environ))
    configure_logs("eval-runner", "INFO", redactor)
    settings = Settings()
    configure_logs("eval-runner", settings.log_level, redactor)
    asyncio.run(serve(settings))


async def serve(settings: Settings) -> None:
    """Work on comparisons until it is told to stop. The small web server only says that we are alive."""
    database = connect(settings)
    # While the control plane starts again, a comparison waits some seconds instead of ending.
    patient = httpx2.AsyncHTTPTransport(retries=5, trust_env=False)
    control_plane = httpx2.AsyncClient(base_url=settings.control_plane_address, timeout=10, transport=patient)
    models = httpx2.AsyncClient(base_url=settings.gateway_address, timeout=LONGEST_ANSWER_SECONDS, trust_env=False)
    runner = Runner(database, Gateway(models, Passes(control_plane, settings.token.get_secret_value())))

    app = create_app("Tomato eval runner")
    add_metrics_page(app)
    server = uvicorn.Server(
        uvicorn.Config(
            app, host=settings.host, port=settings.port, log_config=None, access_log=False, server_header=False
        )
    )
    tasks = [asyncio.create_task(runner.run()) for _ in range(settings.runs_at_once)]
    tasks.append(asyncio.create_task(runner.tidy_up()))
    try:
        await server.serve()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await control_plane.aclose()
        await models.aclose()
        await database.dispose()


if __name__ == "__main__":
    main()
