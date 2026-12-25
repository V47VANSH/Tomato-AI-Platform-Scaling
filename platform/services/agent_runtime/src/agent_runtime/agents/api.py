"""The address of each agent for programs, behind the same door as the models:  /v1/agents/{name}/runs

An answer can take minutes, or days if a person must allow something. So a program gets the id of the run at once, and
asks for the answer later.
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StringConstraints
from sqlalchemy.ext.asyncio import AsyncEngine
from tomato_common.conversations import Conversations
from tomato_common.redaction import Redactor

from agent_runtime.agents import storage
from agent_runtime.agents.engine import make_title
from agent_runtime.agents.networks import find_address, works_from
from agent_runtime.agents.storage import Caller

USES = {"agents": "agents", "customer_passes": "the chat with customers"}
TYPES = {401: "authentication_error", 403: "permission_error", 429: "rate_limit_error"}


class RefusedCall(Exception):
    """It looks like the errors of the gateway, so programs need only one way to read them."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


# Postgres cannot store the letter with the number 0.
STORABLE = r"^[^\x00]*$"


class QuestionToAgent(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000, pattern=STORABLE)]
    session_id: UUID | None = None  # to go on with a conversation


class AgentRunAnswer(BaseModel):
    id: UUID
    session_id: UUID
    status: Literal["queued", "running", "waiting", "done", "failed", "stopped"]
    answer: str | None = None  # as soon as it is done
    problem: str | None = None  # why it failed
    waits_for_person: bool = False


@dataclass(frozen=True)
class Proof:
    """What a call brings with it so that we know who it is."""

    authorization: str = field(repr=False)
    address: str


async def find_caller(database: AsyncEngine, proof: Proof, use: Literal["agents", "customer_passes"]) -> Caller:
    kind, _, key = proof.authorization.partition(" ")
    if kind.lower() == "bearer" and key.startswith("tmt_"):
        async with database.begin() as connection:
            caller = await storage.find_caller(connection, hashlib.sha256(key.encode()).hexdigest(), use)
        if caller is not None and not works_from(caller.networks, proof.address):
            raise RefusedCall(403, "permission_denied", f"This API key does not work from {proof.address}.")
        if caller is not None:
            return caller
    raise RefusedCall(401, "invalid_api_key", f"This key is wrong, has ended, or was not made for {USES[use]}.")


class AgentAddresses:
    def __init__(self, database: AsyncEngine, conversations: Conversations, *, is_behind_proxy: bool = False) -> None:
        self.is_behind_proxy = is_behind_proxy
        self._database = database
        self._conversations = conversations

    async def ask(self, proof: Proof, name: str, question: QuestionToAgent) -> AgentRunAnswer:
        caller = await find_caller(self._database, proof, "agents")
        async with self._database.begin() as connection:
            agent = await storage.find_agent(connection, caller, name)
            if agent is None:
                raise RefusedCall(404, "agent_not_found", f"There is no agent {name!r} that you may use.")
            if await storage.count_open(connection, caller.team_id) >= storage.MOST_OPEN_RUNS_OF_A_TEAM:
                raise RefusedCall(429, "rate_limit_exceeded", "Your team waits for too many answers of agents already.")
            agent_id, team_id = agent
            shown = Redactor().clean_text(question.message)
            session_id = question.session_id
            if session_id is None:
                session_id = await storage.add_session(
                    connection,
                    agent_id,
                    team_id,
                    caller.team_id,
                    caller.person_id,
                    caller.application,
                    make_title(shown),
                )
            elif not await storage.is_session_of(connection, caller, agent_id, session_id):
                raise RefusedCall(404, "session_not_found", "There is no such conversation of yours with this agent.")
            sealed = self._conversations.seal(question.message, str(session_id))
            run_id = await storage.add_run(connection, session_id, agent_id, "api", sealed, shown)
            if run_id is None:
                raise RefusedCall(409, "agent_is_busy", "The agent still works on the question before.")
        return AgentRunAnswer(id=run_id, session_id=session_id, status="queued")

    async def read(self, proof: Proof, run_id: UUID) -> AgentRunAnswer:
        caller = await find_caller(self._database, proof, "agents")
        async with self._database.begin() as connection:
            run = await storage.read_run(connection, caller, run_id)
        if run is None:
            raise RefusedCall(404, "run_not_found", "There is no such run of yours.")
        answer = None if run.answer is None else self._conversations.open(run.answer, str(run.session_id))
        return AgentRunAnswer(
            id=run.id,
            session_id=run.session_id,
            status=run.status,
            answer=answer,
            problem=run.problem or None,
            waits_for_person=run.status == "waiting" and run.waits_for_call is not None,
        )


def proof_reader(*, is_behind_proxy: bool) -> Callable[..., Proof]:
    def read_proof(request: Request, authorization: Annotated[str, Header()] = "") -> Proof:
        return Proof(authorization, find_address(request, is_behind_proxy=is_behind_proxy))

    return read_proof


def create_router(addresses: AgentAddresses) -> APIRouter:
    router = APIRouter(prefix="/v1/agents")

    read_proof = proof_reader(is_behind_proxy=addresses.is_behind_proxy)

    @router.post("/{name}/runs", status_code=202)
    async def ask_agent(
        name: str, question: QuestionToAgent, proof: Annotated[Proof, Depends(read_proof)]
    ) -> AgentRunAnswer:
        return await addresses.ask(proof, name, question)

    @router.get("/runs/{run_id}")
    async def read_run(run_id: UUID, proof: Annotated[Proof, Depends(read_proof)]) -> AgentRunAnswer:
        return await addresses.read(proof, run_id)

    return router


async def say_no(_: Request, refused: Exception) -> JSONResponse:
    assert isinstance(refused, RefusedCall)  # noqa: S101  it is only called for this one
    kind = TYPES.get(refused.status, "invalid_request_error")
    error = {"message": str(refused), "type": kind, "code": refused.code, "param": None}
    return JSONResponse({"error": error}, status_code=refused.status)
