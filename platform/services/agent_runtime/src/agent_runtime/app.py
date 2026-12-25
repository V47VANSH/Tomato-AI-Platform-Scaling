"""The addresses of the agent runtime. Programs reach only those of the agents, and our own services the rest."""

import hmac
from typing import Annotated, Protocol

from fastapi import Depends, FastAPI, Header, HTTPException
from tomato_common.web import add_metrics_page, create_app

from agent_runtime.agents.api import AgentAddresses, RefusedCall, create_router, say_no
from agent_runtime.knowledge.search import Found, NotYours, Question


class Searcher(Protocol):
    async def ask(self, question: Question) -> Found: ...


def create_runtime(search: Searcher, gateway_token: str, agents: AgentAddresses | None = None) -> FastAPI:
    """agents: None if no agent runs here."""
    app = create_app("Tomato agent runtime")
    add_metrics_page(app)
    if agents is not None:
        app.include_router(create_router(agents))
        app.add_exception_handler(RefusedCall, say_no)

    def only_the_gateway(authorization: Annotated[str, Header()] = "") -> None:
        if not hmac.compare_digest(authorization.encode(), f"Bearer {gateway_token}".encode()):
            raise HTTPException(401, "Unknown service")

    @app.post("/internal/knowledge/search", dependencies=[Depends(only_the_gateway)])
    async def search_knowledge(question: Question) -> Found:
        try:
            return await search.ask(question)
        except NotYours as error:
            raise HTTPException(404, "There is no such knowledge base for this team") from error

    return app
