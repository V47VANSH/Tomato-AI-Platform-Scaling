"""Agents: who may build one, make a version live, and switch it off."""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from control_plane.domain.problems import Conflict, Invalid, NotFound
from control_plane.domain.provider_accounts import name_in_company
from control_plane.repositories import agents as rows
from control_plane.repositories import applications as application_rows
from control_plane.repositories import refunds, roles
from control_plane.repositories import teams as team_rows
from control_plane.repositories.agents import Agent, AgentVersion, NewAgentVersion, ScheduleWish
from control_plane.services import applications
from control_plane.services.access import look_as
from control_plane.services.visit import Visit


@dataclass(frozen=True)
class AgentWish:
    title: str
    description: str
    owner_id: UUID | None  # who answers for it
    role_id: UUID
    is_disabled: bool = False


async def find_agent(visit: Visit, agent_id: UUID, *, is_ours: bool = True) -> Agent:
    for agent in await rows.list_agents(visit.connection, look_as(visit)):
        if agent.id == agent_id and (agent.is_ours or not is_ours):
            return agent
    raise NotFound("There is no such agent here.")


async def find_version(visit: Visit, agent_id: UUID, version_id: UUID) -> AgentVersion:
    for version in await rows.list_versions(visit.connection, visit.team_id, agent_id):
        if version.id == version_id:
            return version
    raise NotFound("There is no such version of this agent.")


async def add_agent(visit: Visit, name: str, wish: AgentWish, *, runs_elsewhere: bool) -> UUID:
    """An agent is an application, so its application is made with it."""
    team = await team_rows.read_team(visit.connection, visit.team_id)
    name = name_in_company(team.slug, name, is_platform=team.is_platform)
    await check_role(visit, wish.role_id)
    if await rows.is_name_taken(visit.connection, "agent", name):
        raise Conflict(f'The name "{name}" is taken already.')
    agent_id = await applications.create_application(visit, name, wish.description, wish.owner_id)
    await rows.add_agent(
        visit.connection,
        id=agent_id,
        team_id=visit.team_id,
        name=name,
        title=wish.title,
        runs_elsewhere=runs_elsewhere,
        role_id=wish.role_id,
    )
    after = {"name": name, "title": wish.title, "role_id": wish.role_id, "runs_elsewhere": runs_elsewhere}
    await visit.record("agent.created", "agents", agent_id, after=after)
    return agent_id


async def change_agent(visit: Visit, agent_id: UUID, wish: AgentWish) -> None:
    """Switched off: it stops within a second, also in the middle of its work, wherever it runs."""
    old = await find_agent(visit, agent_id)
    role_id, _ = await rows.read_role(visit.connection, visit.team_id, agent_id)
    if wish.role_id != role_id:
        await check_role(visit, wish.role_id)
    application = await applications.find_application(visit, agent_id)
    if wish.owner_id != application.owner_id:
        await applications.check_owner(visit, wish.owner_id)
    await application_rows.change_application(
        visit.connection,
        visit.team_id,
        agent_id,
        wish.description,
        wish.owner_id,
        is_disabled=wish.is_disabled,
        is_limited=application.is_limited,
        data_level=application.data_level,
    )
    await rows.change_agent(
        visit.connection, agent_id=agent_id, team_id=visit.team_id, title=wish.title, role_id=wish.role_id
    )
    before = {"title": old.title, "description": old.description, "is_disabled": old.is_disabled, "role_id": role_id}
    after = {
        "title": wish.title,
        "description": wish.description,
        "is_disabled": wish.is_disabled,
        "role_id": wish.role_id,
    }
    if application.owner_id != wish.owner_id:
        before["owner_id"], after["owner_id"] = application.owner_id, wish.owner_id
    if before != after:
        await visit.record("agent.changed", "agents", agent_id, before=before, after=after)


async def check_role(visit: Visit, role_id: UUID) -> None:
    """Nobody gives an agent a right that they do not have themselves."""
    role = await roles.find_role_for_team(visit.connection, visit.team_id, role_id)
    if role is None:
        raise Invalid("There is no such role in this team.")
    visit.access.check_may_give(role.permissions)


async def add_version(visit: Visit, agent_id: UUID, version: NewAgentVersion) -> UUID:
    """It can be tried at once, and is for nobody else until somebody makes it live."""
    agent = await find_agent(visit, agent_id)
    if agent.runs_elsewhere:
        raise Invalid("This agent runs elsewhere, so its versions are not here.")
    role_id, _ = await rows.read_role(visit.connection, visit.team_id, agent_id)
    known = {thing.id for thing in await rows.list_things(visit.connection, visit.team_id, agent_id, role_id)}
    if not known.issuperset(version.things):
        raise Invalid("The agent may not use everything that you have chosen. Please look at your choice again.")
    if version.serves_customers and await refunds.read_rules(visit.connection, visit.team_id) is None:
        raise Invalid("Your team does not serve customers. The Platform team can allow it.")
    version_id, number = await rows.add_version(visit.connection, visit.team_id, agent_id, visit.person.id, version)
    after = {"agent": agent.name, "number": number, **vars(version)}
    await visit.record("agent.version_added", "agent_versions", version_id, after=after)
    return version_id


async def make_live(visit: Visit, agent_id: UUID, version_id: UUID) -> None:
    """Also an older one, to go back. Conversations go on with the version that is live at their next question."""
    agent = await find_agent(visit, agent_id)
    version = await find_version(visit, agent_id, version_id)
    _, live = await rows.read_role(visit.connection, visit.team_id, agent_id)
    if live == version_id:
        raise Conflict("This version is live already.")
    await rows.make_live(visit.connection, visit.team_id, agent_id, version_id)
    after = {"agent": agent.name, "live_version": version.number}
    await visit.record("agent.released", "agents", agent_id, after=after)


async def add_schedule(visit: Visit, agent_id: UUID, wish: ScheduleWish) -> UUID:
    agent = await find_agent(visit, agent_id)
    if agent.runs_elsewhere:
        raise Invalid("This agent runs elsewhere, so we cannot start it.")
    schedule_id = await rows.add_schedule(visit.connection, visit.team_id, agent_id, visit.person.id, wish)
    after = {"agent": agent.name, **describe(wish)}
    await visit.record("agent.schedule_added", "agent_schedules", schedule_id, after=after)
    return schedule_id


async def change_schedule(visit: Visit, agent_id: UUID, schedule_id: UUID, wish: ScheduleWish) -> None:
    agent = await find_agent(visit, agent_id)
    if not await rows.change_schedule(visit.connection, visit.team_id, agent_id, schedule_id, wish):
        raise NotFound("There is no such line in the timetable.")
    after = {"agent": agent.name, **describe(wish)}
    await visit.record("agent.schedule_changed", "agent_schedules", schedule_id, after=after)


async def remove_schedule(visit: Visit, agent_id: UUID, schedule_id: UUID) -> None:
    name = await rows.remove_schedule(visit.connection, visit.team_id, agent_id, schedule_id)
    if name is None:
        raise NotFound("There is no such line in the timetable.")
    await visit.record("agent.schedule_removed", "agent_schedules", schedule_id, before={"name": name})


def describe(wish: ScheduleWish) -> dict[str, object]:
    days: Sequence[int] = sorted(wish.days)
    return {
        "name": wish.name,
        "question": wish.question,
        "days": days,
        "at_time": wish.at_time.isoformat(timespec="minutes"),
        "enabled": wish.enabled,
    }


async def forget(visit: Visit, agent_id: UUID, memory_id: UUID) -> None:
    if not await rows.forget(visit.connection, agent_id, visit.person.id, memory_id):
        raise NotFound("There is no such note about you.")
