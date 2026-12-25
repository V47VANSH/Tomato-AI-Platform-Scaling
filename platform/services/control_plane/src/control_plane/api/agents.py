"""Agents: build one, try it, make it live, talk to it, and see what it did."""

from datetime import UTC, datetime, time
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints

from control_plane.api.forms import Created, Name, Slug
from control_plane.api.service_access import ServiceAccess
from control_plane.api.team_access import TeamRules
from control_plane.domain.passes import LASTS, PassKeys
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Unavailable
from control_plane.repositories import agent_runs as run_rows
from control_plane.repositories import agents as rows
from control_plane.repositories import refunds
from control_plane.repositories.agents import NewAgentVersion, ScheduleWish
from control_plane.services import agents, applications
from control_plane.services.access import look_as
from control_plane.services.agent_runs import AgentRuns, Conversation
from control_plane.services.agents import AgentWish
from control_plane.services.kept import may_read_texts_of
from control_plane.services.visit import Visit

LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50_000)]
ToAgent = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
ModelName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Day = Annotated[int, Field(ge=1, le=7)]  # 1 is Monday


class AgentForm(BaseModel):
    title: Name
    description: Note = ""
    owner_id: UUID | None = None  # who answers for it
    role_id: UUID
    is_disabled: bool = False

    def as_wish(self) -> AgentWish:
        return AgentWish(self.title, self.description, self.owner_id, self.role_id, self.is_disabled)


class NewAgent(AgentForm):
    name: Slug  # for a team, its own name is put in front
    runs_elsewhere: bool = False


class AgentVersionForm(BaseModel):
    instructions: LongText
    model: ModelName  # or a route
    things: Annotated[list[UUID], Field(max_length=100)] = []
    remembers: bool = False
    serves_customers: bool = False  # it reads the orders of the customer it talks to, and asks for refunds
    most_steps: Annotated[int, Field(ge=1, le=100)] = 20
    most_seconds: Annotated[int, Field(ge=5, le=3600)] = 300
    most_tokens: Annotated[int, Field(ge=1000, le=10_000_000)] = 200_000
    note: Note = ""  # what is new

    def as_version(self) -> NewAgentVersion:
        return NewAgentVersion(
            instructions=self.instructions,
            model=self.model,
            things=list(dict.fromkeys(self.things)),
            remembers=self.remembers,
            serves_customers=self.serves_customers,
            most_steps=self.most_steps,
            most_seconds=self.most_seconds,
            most_tokens=self.most_tokens,
            note=self.note,
        )


class AgentInside(BaseModel):
    role_id: UUID
    owner_id: UUID | None
    live_version_id: UUID | None
    versions: list[rows.AgentVersion]  # the newest first
    schedules: list[rows.AgentSchedule]
    choices: list[rows.AgentThing]  # what it could use now
    may_serve_customers: bool  # the Platform team allows this team to refund


class LiveVersion(BaseModel):
    version_id: UUID


class AgentScheduleForm(BaseModel):
    name: Name
    question: ToAgent
    days: Annotated[list[Day], Field(min_length=1, max_length=7)]
    at_time: time  # in India
    enabled: bool = True

    def as_wish(self) -> ScheduleWish:
        return ScheduleWish(
            self.name, self.question, sorted(set(self.days)), self.at_time.replace(tzinfo=None), self.enabled
        )


class NewConversation(BaseModel):
    question: ToAgent
    version_id: UUID | None = None  # to try this one. None: the one that is live


class NextQuestion(BaseModel):
    question: ToAgent


class PassForAgent(BaseModel):
    agent_id: UUID
    person_id: UUID | None  # for whom it works
    team_id: UUID | None  # in which of their teams they asked


class AgentPass(BaseModel):
    secret: str
    ends_at: datetime


def create_router(rules: TeamRules, runs: AgentRuns) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}/agents", tags=["agents"])
    may_edit = rules.may(Permission.AGENTS_EDIT)
    one = "/{agent_id}"
    session = f"{one}/sessions/{{session_id}}"

    @router.get("")
    async def list_agents(visit: Annotated[Visit, rules.may_look]) -> list[rows.Agent]:
        """Those of this team, and those of others that it knows."""
        return await rows.list_agents(visit.connection, look_as(visit))

    @router.post("", status_code=201)
    async def create_agent(visit: Annotated[Visit, may_edit], form: NewAgent) -> Created:
        """Also one that runs elsewhere: it is here to have an owner, a list of what it may use, and an off switch."""
        return Created(id=await agents.add_agent(visit, form.name, form.as_wish(), runs_elsewhere=form.runs_elsewhere))

    @router.get(one)
    async def read_agent(visit: Annotated[Visit, rules.may_belong], agent_id: UUID) -> AgentInside:
        """How one of this team is set up."""
        await agents.find_agent(visit, agent_id)
        role_id, live = await rows.read_role(visit.connection, visit.team_id, agent_id)
        application = await applications.find_application(visit, agent_id)
        return AgentInside(
            role_id=role_id,
            owner_id=application.owner_id,
            live_version_id=live,
            versions=await rows.list_versions(visit.connection, visit.team_id, agent_id),
            schedules=await rows.list_schedules(visit.connection, visit.team_id, agent_id),
            choices=await rows.list_things(visit.connection, visit.team_id, agent_id, role_id),
            may_serve_customers=await refunds.read_rules(visit.connection, visit.team_id) is not None,
        )

    @router.put(one, status_code=204)
    async def change_agent(visit: Annotated[Visit, may_edit], agent_id: UUID, form: AgentForm) -> None:
        """Switched off: it stops within a second, wherever it runs."""
        await agents.change_agent(visit, agent_id, form.as_wish())

    @router.post(f"{one}/versions", status_code=201)
    async def add_agent_version(visit: Annotated[Visit, may_edit], agent_id: UUID, form: AgentVersionForm) -> Created:
        return Created(id=await agents.add_version(visit, agent_id, form.as_version()))

    @router.put(f"{one}/live", status_code=204)
    async def make_agent_version_live(
        visit: Annotated[Visit, rules.may(Permission.RELEASES_PUBLISH)], agent_id: UUID, form: LiveVersion
    ) -> None:
        """Also an older one, to go back."""
        await agents.make_live(visit, agent_id, form.version_id)

    @router.post(f"{one}/schedules", status_code=201)
    async def add_agent_schedule(visit: Annotated[Visit, may_edit], agent_id: UUID, form: AgentScheduleForm) -> Created:
        return Created(id=await agents.add_schedule(visit, agent_id, form.as_wish()))

    @router.put(f"{one}/schedules/{{schedule_id}}", status_code=204)
    async def change_agent_schedule(
        visit: Annotated[Visit, may_edit], agent_id: UUID, schedule_id: UUID, form: AgentScheduleForm
    ) -> None:
        await agents.change_schedule(visit, agent_id, schedule_id, form.as_wish())

    @router.delete(f"{one}/schedules/{{schedule_id}}", status_code=204)
    async def remove_agent_schedule(visit: Annotated[Visit, may_edit], agent_id: UUID, schedule_id: UUID) -> None:
        await agents.remove_schedule(visit, agent_id, schedule_id)

    @router.get(f"{one}/runs")
    async def list_agent_runs(visit: Annotated[Visit, rules.may_belong], agent_id: UUID) -> list[run_rows.AgentRun]:
        """What it did last, whoever asked."""
        await agents.find_agent(visit, agent_id)
        may_read = visit.access.allows(Permission.MESSAGES_READ) and await may_read_texts_of(visit, agent_id)
        return await run_rows.list_runs(visit.connection, visit.team_id, agent_id, visit.person.id, may_read=may_read)

    @router.get(f"{one}/sessions")
    async def list_my_conversations(
        visit: Annotated[Visit, rules.may_belong], agent_id: UUID
    ) -> list[run_rows.AgentSession]:
        return await run_rows.list_sessions(visit.connection, visit.team_id, agent_id, visit.person.id)

    @router.post(f"{one}/sessions", status_code=201)
    async def ask_agent(visit: Annotated[Visit, rules.may_belong], agent_id: UUID, form: NewConversation) -> Created:
        """The answer comes later: read the conversation again until it is there."""
        return Created(id=await runs.begin(visit, agent_id, form.question, form.version_id))

    @router.get(session)
    async def read_conversation(
        visit: Annotated[Visit, rules.may_belong], agent_id: UUID, session_id: UUID
    ) -> Conversation:
        return await runs.read(visit, agent_id, session_id)

    @router.post(f"{session}/questions", status_code=204)
    async def ask_agent_again(
        visit: Annotated[Visit, rules.may_belong], agent_id: UUID, session_id: UUID, form: NextQuestion
    ) -> None:
        await runs.go_on(visit, agent_id, session_id, form.question)

    @router.post(f"{session}/runs/{{run_id}}/stop", status_code=204)
    async def stop_agent_run(
        visit: Annotated[Visit, rules.may_belong], agent_id: UUID, session_id: UUID, run_id: UUID
    ) -> None:
        await runs.stop(visit, agent_id, session_id, run_id)

    @router.get(f"{one}/memories")
    async def list_what_it_remembers(
        visit: Annotated[Visit, rules.may_belong], agent_id: UUID
    ) -> list[rows.AgentMemory]:
        """What the agent has noted about you."""
        return await rows.list_memories(visit.connection, agent_id, visit.person.id)

    @router.delete(f"{one}/memories/{{memory_id}}", status_code=204)
    async def forget_about_me(visit: Annotated[Visit, rules.may_belong], agent_id: UUID, memory_id: UUID) -> None:
        await agents.forget(visit, agent_id, memory_id)

    return router


def create_internal_router(keys: PassKeys, access: ServiceAccess) -> APIRouter:
    router = APIRouter(dependencies=[Depends(access.only("agent_runtime"))])

    @router.post("/internal/agent-passes")
    async def issue_agent_pass(form: PassForAgent) -> AgentPass:
        """With it, the agent runtime comes to the gateways. They decide whether the agent and the person still may."""
        if not keys.can_sign:
            raise Unavailable("Agents are switched off. The control plane needs TOMATO_PASS_SIGNING_KEY for them.")
        now = datetime.now(UTC)
        secret = keys.issue_for_agent(form.agent_id, now, form.person_id, form.team_id)
        return AgentPass(secret=secret, ends_at=now + LASTS)

    return router
