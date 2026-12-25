"""Ask an agent something, and read what it did."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from tomato_common.conversations import Conversations
from tomato_common.redaction import Redactor

from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Conflict, NotAllowed, NotFound, Unavailable
from control_plane.repositories import agent_runs as rows
from control_plane.repositories.agent_runs import AgentStep, Began, RunStatus, SealedRun, SessionFacts, WaitsFor
from control_plane.services import agents
from control_plane.services.kept import may_read_texts_of
from control_plane.services.visit import Visit

LONGEST_TITLE = 80


class Turn(BaseModel):
    """One question, and the answer as far as there is one."""

    id: UUID
    status: RunStatus
    is_trial: bool  # with a version that was chosen by hand
    version: int  # 0: of another team, which does not say
    question: str
    answer: str
    problem: str
    waits_for: WaitsFor | None
    steps: list[AgentStep]
    created_at: datetime


class Conversation(BaseModel):
    id: UUID
    title: str
    is_mine: bool
    turns: list[Turn]


class AgentRuns:
    def __init__(self, token: str) -> None:
        """token: that of the agent runtime. Without one nothing runs, and everything else works."""
        self._conversations = Conversations(token) if token else None

    async def begin(self, visit: Visit, agent_id: UUID, question: str, version_id: UUID | None) -> UUID:
        """version_id: to try this one. None: the live one, as for everybody."""
        owner_id, chosen, began = await self._choose_version(visit, agent_id, version_id)
        session_id = await rows.add_session(
            visit.connection,
            agent_id=agent_id,
            owner_id=owner_id,
            team_id=visit.team_id,
            person_id=visit.person.id,
            title=shorten(Redactor().clean_text(question)),
        )
        await self._ask(visit, agent_id, owner_id, session_id, chosen, began, question)
        return session_id

    async def go_on(self, visit: Visit, agent_id: UUID, session_id: UUID, question: str) -> None:
        session = await self._find_session(visit, agent_id, session_id)
        if not is_theirs(visit, session):
            raise NotAllowed("This is the conversation of somebody else.")
        last_version, last_began = await rows.read_last_run(visit.connection, session_id)
        tried = last_version if last_began == "trial" else None
        owner_id, chosen, began = await self._choose_version(visit, agent_id, tried)
        await self._ask(visit, agent_id, owner_id, session_id, chosen, began, question)

    async def _choose_version(self, visit: Visit, agent_id: UUID, tried: UUID | None) -> tuple[UUID, UUID, Began]:
        """The team of the agent, the version, and how the run begins."""
        agent = await agents.find_agent(visit, agent_id, is_ours=False)
        if agent.is_disabled:
            raise Conflict("This agent is switched off.")
        if agent.runs_elsewhere:
            raise Conflict("This agent runs elsewhere. Please ask it there.")
        if tried is not None:
            visit.access.check(Permission.AGENTS_EDIT)
            await agents.find_version(visit, agent_id, tried)
            return visit.team_id, tried, "trial"
        owner_id, live = await rows.find_live(visit.connection, agent_id)
        if live is None:
            raise Conflict("No version of this agent is live yet.")
        if not agent.is_mine:
            raise NotAllowed("You may not use this agent. You can ask its team for access.")
        return owner_id, live, "chat"

    async def _ask(
        self,
        visit: Visit,
        agent_id: UUID,
        owner_id: UUID,
        session_id: UUID,
        version_id: UUID,
        began: Began,
        question: str,
    ) -> None:
        if self._conversations is None:
            raise Unavailable(
                "Agents are switched off here. The control plane needs TOMATO_AGENT_RUNTIME_TOKEN for them."
            )
        run_id = await rows.add_run(
            visit.connection,
            session_id=session_id,
            agent_id=agent_id,
            owner_id=owner_id,
            version_id=version_id,
            began=began,
            question=self._conversations.seal(question, str(session_id)),
            question_shown=Redactor().clean_text(question),
        )
        if run_id is None:
            raise Conflict("The agent is still busy with your question before. Please wait, or stop it.")

    async def _find_session(self, visit: Visit, agent_id: UUID, session_id: UUID) -> SessionFacts:
        session = await rows.find_session(visit.connection, agent_id, session_id)
        if session is None:
            raise NotFound("There is no such conversation here.")
        return session

    async def read(self, visit: Visit, agent_id: UUID, session_id: UUID) -> Conversation:
        """Whoever asked reads everything. Others of the agent's team read it without personal data, if they may read
        messages, and otherwise see only what was done."""
        session = await self._find_session(visit, agent_id, session_id)
        is_mine = is_theirs(visit, session)
        may_read = is_mine or (
            visit.access.allows(Permission.MESSAGES_READ) and await may_read_texts_of(visit, agent_id)
        )
        steps = await rows.list_steps(visit.connection, session_id)
        turns = []
        for run in await rows.list_runs_of_session(visit.connection, session_id):
            question, answer = self._read_words(run, str(session_id), is_mine=is_mine, may_read=may_read)
            waits_for = None
            if run.status == "waiting" and run.waits_for_call is not None and may_read:
                waits_for = await rows.find_waiting(visit.connection, run.waits_for_call, visit.person.id)
            turns.append(
                Turn(
                    id=run.id,
                    status=run.status,
                    is_trial=run.began == "trial",
                    version=run.version,
                    question=question,
                    answer=answer,
                    problem=run.problem,
                    waits_for=waits_for,
                    steps=[step if may_read else without_words(step) for step in steps.get(run.id, [])],
                    created_at=run.created_at,
                )
            )
        return Conversation(id=session_id, title=session.title if may_read else "", is_mine=is_mine, turns=turns)

    def _read_words(self, run: SealedRun, session: str, *, is_mine: bool, may_read: bool) -> tuple[str, str]:
        if not may_read:
            return "", ""
        if not is_mine or self._conversations is None:
            return run.question_shown, run.answer_shown
        question = self._conversations.open(run.question, session)
        answer = None if run.answer is None else self._conversations.open(run.answer, session)
        return question or run.question_shown, answer or run.answer_shown

    async def stop(self, visit: Visit, agent_id: UUID, session_id: UUID, run_id: UUID) -> None:
        """What a tool does at this moment, it still does. Nothing follows after it."""
        session = await self._find_session(visit, agent_id, session_id)
        if not is_theirs(visit, session):
            visit.access.check(Permission.AGENTS_EDIT)
        if not await rows.stop(visit.connection, agent_id, run_id):
            raise Conflict("It is finished already.")


def is_theirs(visit: Visit, session: SessionFacts) -> bool:
    return session.person_id == visit.person.id and session.asked_by_team == visit.team_id


def without_words(step: AgentStep) -> AgentStep:
    return step.model_copy(update={"arguments": None, "result": None})


def shorten(question: str) -> str:
    line = " ".join(question.split())
    return line if len(line) <= LONGEST_TITLE else f"{line[: LONGEST_TITLE - 1]}…"
