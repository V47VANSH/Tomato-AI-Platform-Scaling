"""Saved prompts, their versions and labels (docs/decisions/0065)."""

import json
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.prompts import PRODUCTION, PromptText, PromptVariable
from control_plane.repositories.access import Viewer


class Prompt(BaseModel):
    id: UUID
    name: str
    description: str
    team: str  # whose it is
    is_ours: bool
    has_team: bool  # this team may use it
    versions: int
    live_number: int | None  # the version in production. None: there is none yet
    live_since: datetime | None


class PromptVersion(PromptText):
    id: UUID
    number: int
    variables: list[PromptVariable]
    note: str
    made_by: str | None
    created_at: datetime


class PromptLabel(BaseModel):
    label: str
    version_id: UUID
    number: int
    changed_by: str | None
    changed_at: datetime


# How many versions a prompt of another team has is only known for one that this team may see.
LIST_PROMPTS = """
WITH opened AS (SELECT thing_id FROM control.opened_things(:team_id))
SELECT prompts.id, prompts.name, prompts.description, control.name_of('team', prompts.team_id) AS team,
  prompts.team_id = :team_id AS is_ours, prompts.id IN (SELECT thing_id FROM opened) AS has_team,
  (SELECT count(*) FROM control.prompt_versions WHERE prompt_id = prompts.id) AS versions,
  live.number AS live_number, labels.changed_at AS live_since
FROM control.prompts
LEFT JOIN control.prompt_labels AS labels ON labels.prompt_id = prompts.id AND labels.label = 'production'
LEFT JOIN control.prompt_versions AS live ON live.id = labels.version_id
WHERE prompts.team_id = :team_id OR prompts.id IN (SELECT control.known_things(:team_id))
ORDER BY prompts.team_id = :team_id DESC, prompts.name
"""
ADD_PROMPT = """
INSERT INTO control.prompts (team_id, name, description) VALUES (:team_id, :name, :description) RETURNING id
"""
CHANGE_PROMPT = "UPDATE control.prompts SET description = :description WHERE id = :prompt_id AND team_id = :team_id"
REMOVE_PROMPT = "DELETE FROM control.prompts WHERE id = :prompt_id AND team_id = :team_id"

LIST_VERSIONS = """
SELECT id, number, messages, variables, model, temperature::float AS temperature, max_tokens, answer_schema, note,
  control.name_of('person', created_by) AS made_by, created_at
FROM control.prompt_versions WHERE prompt_id = :prompt_id AND team_id = :team_id
ORDER BY number DESC
"""
ADD_VERSION = """
INSERT INTO control.prompt_versions (
  prompt_id, team_id, number, messages, variables, model, temperature, max_tokens, answer_schema, note, created_by
)
SELECT :prompt_id, :team_id, coalesce(max(number), 0) + 1, cast(:messages AS jsonb), cast(:variables AS jsonb), :model,
  :temperature, :max_tokens, cast(:answer_schema AS jsonb), :note, :person_id
FROM control.prompt_versions WHERE prompt_id = :prompt_id
RETURNING id, number
"""

LIST_LABELS = """
SELECT label, version_id, versions.number, control.name_of('person', changed_by) AS changed_by, changed_at
FROM control.prompt_labels AS labels JOIN control.prompt_versions AS versions ON versions.id = labels.version_id
WHERE labels.prompt_id = :prompt_id AND labels.team_id = :team_id
ORDER BY label <> 'production', label
"""
SET_LABEL = """
INSERT INTO control.prompt_labels (prompt_id, team_id, label, version_id, changed_by)
VALUES (:prompt_id, :team_id, :label, :version_id, :person_id)
ON CONFLICT (prompt_id, label) DO UPDATE
SET version_id = excluded.version_id, changed_by = excluded.changed_by, changed_at = now()
"""
REMOVE_LABEL = (
    "DELETE FROM control.prompt_labels WHERE prompt_id = :prompt_id AND team_id = :team_id AND label = :label"
)

# The lock makes two people who add a version at the same moment do it one after the other.
LOCK_PROMPT = "SELECT FROM control.prompts WHERE id = :prompt_id AND team_id = :team_id FOR UPDATE"

READ_RULE = "SELECT release_needs_approval FROM control.teams WHERE id = :team_id"
SET_RULE = "UPDATE control.teams SET release_needs_approval = :needs_approval WHERE id = :team_id"


async def list_prompts(connection: AsyncConnection, viewer: Viewer) -> list[Prompt]:
    rows = await connection.execute(text(LIST_PROMPTS), {"team_id": viewer.team_id})
    return [Prompt(**row) for row in rows.mappings()]


async def add_prompt(connection: AsyncConnection, team_id: UUID, name: str, description: str) -> UUID:
    values = {"team_id": team_id, "name": name, "description": description}
    prompt_id: UUID = (await connection.execute(text(ADD_PROMPT), values)).scalar_one()
    return prompt_id


async def change_prompt(connection: AsyncConnection, team_id: UUID, prompt_id: UUID, description: str) -> None:
    values = {"team_id": team_id, "prompt_id": prompt_id, "description": description}
    await connection.execute(text(CHANGE_PROMPT), values)


async def remove_prompt(connection: AsyncConnection, team_id: UUID, prompt_id: UUID) -> None:
    await connection.execute(text(REMOVE_PROMPT), {"team_id": team_id, "prompt_id": prompt_id})


async def list_versions(connection: AsyncConnection, team_id: UUID, prompt_id: UUID) -> list[PromptVersion]:
    """The newest first."""
    rows = await connection.execute(text(LIST_VERSIONS), {"team_id": team_id, "prompt_id": prompt_id})
    return [PromptVersion(**row) for row in rows.mappings()]


async def add_version(
    connection: AsyncConnection,
    team_id: UUID,
    prompt_id: UUID,
    person_id: UUID,
    prompt: PromptText,
    variables: Sequence[PromptVariable],
    note: str,
) -> tuple[UUID, int]:
    """Its id and its number."""
    await connection.execute(text(LOCK_PROMPT), {"team_id": team_id, "prompt_id": prompt_id})
    values = {
        "team_id": team_id,
        "prompt_id": prompt_id,
        "person_id": person_id,
        "messages": json.dumps([message.model_dump() for message in prompt.messages]),
        "variables": json.dumps([variable.model_dump() for variable in variables]),
        "model": prompt.model,
        "temperature": prompt.temperature,
        "max_tokens": prompt.max_tokens,
        "answer_schema": None if prompt.answer_schema is None else json.dumps(prompt.answer_schema),
        "note": note,
    }
    row = (await connection.execute(text(ADD_VERSION), values)).one()
    return row.id, row.number


async def list_labels(connection: AsyncConnection, team_id: UUID, prompt_id: UUID) -> list[PromptLabel]:
    rows = await connection.execute(text(LIST_LABELS), {"team_id": team_id, "prompt_id": prompt_id})
    return [PromptLabel(**row) for row in rows.mappings()]


async def set_label(
    connection: AsyncConnection, team_id: UUID, prompt_id: UUID, person_id: UUID, label: str, version_id: UUID
) -> None:
    values = {
        "team_id": team_id,
        "prompt_id": prompt_id,
        "person_id": person_id,
        "label": label,
        "version_id": version_id,
    }
    await connection.execute(text(SET_LABEL), values)


async def remove_label(connection: AsyncConnection, team_id: UUID, prompt_id: UUID, label: str) -> None:
    values = {"team_id": team_id, "prompt_id": prompt_id, "label": label}
    await connection.execute(text(REMOVE_LABEL), values)


async def release_needs_approval(connection: AsyncConnection, team_id: UUID) -> bool:
    needs_approval: bool = (await connection.execute(text(READ_RULE), {"team_id": team_id})).scalar_one()
    return needs_approval


async def set_release_rule(connection: AsyncConnection, team_id: UUID, *, needs_approval: bool) -> None:
    await connection.execute(text(SET_RULE), {"team_id": team_id, "needs_approval": needs_approval})


def is_live(labels: Sequence[PromptLabel]) -> bool:
    return any(label.label == PRODUCTION for label in labels)
