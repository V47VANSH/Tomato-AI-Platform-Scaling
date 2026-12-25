"""Skills: instructions for one kind of work, which many agents can read."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.repositories.access import Viewer


class Skill(BaseModel):
    id: UUID
    name: str
    description: str  # when an agent should read it
    content: str
    enabled: bool
    team: str  # whose it is
    is_ours: bool
    has_team: bool  # this team may use it
    changed_by: str | None
    changed_at: datetime
    agents: int  # of this team, that use it in the version that is live


LIST_SKILLS = """
WITH opened AS (SELECT thing_id FROM control.opened_things(:team_id))
SELECT id, name, description, content, enabled, control.name_of('team', team_id) AS team,
  team_id = :team_id AS is_ours, id IN (SELECT thing_id FROM opened) AS has_team,
  control.name_of('person', changed_by) AS changed_by, changed_at,
  (
    SELECT count(*) FROM control.agents
    JOIN control.agent_versions AS versions ON versions.id = agents.live_version_id
    WHERE agents.team_id = :team_id AND skills.id = ANY (versions.things)
  ) AS agents
FROM control.skills
WHERE team_id = :team_id OR id IN (SELECT control.known_things(:team_id))
ORDER BY team_id = :team_id DESC, name
"""
ADD_SKILL = """
INSERT INTO control.skills (team_id, name, description, content, changed_by)
VALUES (:team_id, :name, :description, :content, :person_id) RETURNING id
"""
CHANGE_SKILL = """
UPDATE control.skills SET description = :description, content = :content, enabled = :enabled, changed_by = :person_id,
  changed_at = now()
WHERE id = :skill_id AND team_id = :team_id
"""
REMOVE_SKILL = "DELETE FROM control.skills WHERE id = :skill_id AND team_id = :team_id"


async def list_skills(connection: AsyncConnection, viewer: Viewer) -> list[Skill]:
    rows = await connection.execute(text(LIST_SKILLS), {"team_id": viewer.team_id})
    return [Skill(**row) for row in rows.mappings()]


async def add_skill(connection: AsyncConnection, **values: object) -> UUID:
    skill_id: UUID = (await connection.execute(text(ADD_SKILL), values)).scalar_one()
    return skill_id


async def change_skill(connection: AsyncConnection, **values: object) -> None:
    await connection.execute(text(CHANGE_SKILL), values)


async def remove_skill(connection: AsyncConnection, team_id: UUID, skill_id: UUID) -> None:
    await connection.execute(text(REMOVE_SKILL), {"team_id": team_id, "skill_id": skill_id})
