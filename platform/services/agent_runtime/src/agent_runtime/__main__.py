"""Start the agent runtime:  python -m agent_runtime"""

import asyncio
import os

import uvicorn
from tomato_common.logs import configure_logs
from tomato_common.redaction import Redactor, find_secrets

from agent_runtime.agents.parts import connect_agents
from agent_runtime.app import create_runtime
from agent_runtime.database import connect
from agent_runtime.embedder import Embedder, connect_embedder
from agent_runtime.knowledge.housekeeping import forget_old_searches
from agent_runtime.knowledge.indexer import Indexer
from agent_runtime.knowledge.search import Search
from agent_runtime.settings import Settings


def main() -> None:
    redactor = Redactor(find_secrets(os.environ))
    configure_logs("agent-runtime", "INFO", redactor)
    settings = Settings()
    configure_logs("agent-runtime", settings.log_level, redactor)
    asyncio.run(serve(settings))


async def serve(settings: Settings) -> None:
    """Answer questions, and read documents beside it, until it is told to stop."""
    database = connect(settings)
    connection = connect_embedder(settings.embedder_address)
    embedder = Embedder(connection)
    agents = connect_agents(settings, database)
    app = create_runtime(
        Search(database, embedder),
        settings.gateway_token.get_secret_value(),
        agents.addresses if agents else None,
        agents.customers if agents else None,
    )
    server = uvicorn.Server(
        uvicorn.Config(
            app, host=settings.host, port=settings.port, log_config=None, access_log=False, server_header=False
        )
    )
    tasks = [asyncio.create_task(Indexer(database, embedder).run()) for _ in range(settings.readers)]
    tasks.append(asyncio.create_task(forget_old_searches(database)))
    if agents:
        tasks += [asyncio.create_task(work) for work in agents.list_work()]
    try:
        await server.serve()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)  # an agent notes how far it is
        if agents:
            await agents.close()
        await connection.aclose()
        await database.dispose()


if __name__ == "__main__":
    main()
