"""Puts together what is needed to run agents."""

from collections.abc import Coroutine
from dataclasses import dataclass

import httpx2
from sqlalchemy.ext.asyncio import AsyncEngine
from tomato_common.conversations import Conversations

from agent_runtime.agents.api import AgentAddresses
from agent_runtime.agents.engine import Engine
from agent_runtime.agents.gateway import LONGEST_ANSWER_SECONDS, Gateway, Passes
from agent_runtime.agents.worker import Timetable, Worker
from agent_runtime.customers.api import CustomerAddresses
from agent_runtime.settings import Settings


@dataclass(frozen=True)
class Agents:
    addresses: AgentAddresses
    customers: CustomerAddresses
    workers: list[Worker]
    timetable: Timetable
    connections: list[httpx2.AsyncClient]

    def list_work(self) -> list[Coroutine[None, None, None]]:
        return [self.timetable.run(), *(worker.run() for worker in self.workers)]

    async def close(self) -> None:
        for connection in self.connections:
            await connection.aclose()


def connect_agents(settings: Settings, database: AsyncEngine) -> Agents | None:
    """None: there is no token, so no agent runs here."""
    token = settings.token.get_secret_value()
    if not token:
        return None
    control_plane = httpx2.AsyncClient(base_url=settings.control_plane_address, timeout=10, trust_env=False)
    models, tools = (
        httpx2.AsyncClient(base_url=address, timeout=LONGEST_ANSWER_SECONDS, trust_env=False)
        for address in (settings.gateway_address, settings.tool_gateway_address)
    )
    conversations = Conversations(token)
    engine = Engine(database, Gateway(models, tools, Passes(control_plane, token)), conversations)
    return Agents(
        addresses=AgentAddresses(database, conversations, is_behind_proxy=settings.behind_proxy),
        customers=CustomerAddresses(database, conversations, is_behind_proxy=settings.behind_proxy),
        workers=[Worker(database, engine) for _ in range(settings.workers)],
        timetable=Timetable(database, conversations),
        connections=[control_plane, models, tools],
    )
