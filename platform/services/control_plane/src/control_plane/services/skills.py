"""Skills: who may write one."""

from dataclasses import dataclass
from uuid import UUID

from control_plane.domain.problems import Conflict, NotFound
from control_plane.domain.provider_accounts import name_in_company
from control_plane.repositories import skills as rows
from control_plane.repositories import teams as team_rows
from control_plane.repositories.agents import is_name_taken
from control_plane.repositories.skills import Skill
from control_plane.services.access import look_as
from control_plane.services.visit import Visit


@dataclass(frozen=True)
class SkillWish:
    description: str
    content: str
    enabled: bool = True


async def find_skill(visit: Visit, skill_id: UUID) -> Skill:
    for skill in await rows.list_skills(visit.connection, look_as(visit)):
        if skill.id == skill_id and skill.is_ours:
            return skill
    raise NotFound("There is no such skill in this team.")


async def add_skill(visit: Visit, name: str, wish: SkillWish) -> UUID:
    team = await team_rows.read_team(visit.connection, visit.team_id)
    name = name_in_company(team.slug, name, is_platform=team.is_platform)
    if await is_name_taken(visit.connection, "skill", name):
        raise Conflict(f'The name "{name}" is taken already.')
    skill_id = await rows.add_skill(
        visit.connection,
        team_id=visit.team_id,
        person_id=visit.person.id,
        name=name,
        description=wish.description,
        content=wish.content,
    )
    await visit.record("skill.added", "skills", skill_id, after={"name": name, **vars(wish)})
    return skill_id


async def change_skill(visit: Visit, skill_id: UUID, wish: SkillWish) -> None:
    """It counts from the next question of every agent that uses it. The audit log keeps the text before."""
    old = await find_skill(visit, skill_id)
    await rows.change_skill(
        visit.connection, team_id=visit.team_id, person_id=visit.person.id, skill_id=skill_id, **vars(wish)
    )
    before = old.model_dump(include={"description", "content", "enabled"})
    await visit.record("skill.changed", "skills", skill_id, before=before, after=vars(wish))


async def remove_skill(visit: Visit, skill_id: UUID) -> None:
    old = await find_skill(visit, skill_id)
    if old.agents:
        raise Conflict("Agents still use it. Please take it out of them first.")
    await rows.remove_skill(visit.connection, visit.team_id, skill_id)
    before = {"name": old.name, "description": old.description, "content": old.content}
    await visit.record("skill.removed", "skills", skill_id, before=before)
