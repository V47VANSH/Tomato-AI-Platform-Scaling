"""How long texts are kept, and who may read them."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

# role: whoever may read messages in this team. owner: of these, only the one who answers for the application.
Readers = Literal["role", "owner", "nobody"]


class ApplicationTexts(BaseModel):
    id: UUID
    name: str
    owner_id: UUID | None
    keeps_texts: bool
    text_readers: Readers


# FOR UPDATE: two changes at the same moment follow each other, so each entry of the audit log says what was before it.
READ_DAYS = "SELECT text_days FROM control.teams WHERE id = :team_id"
LOCK_DAYS = f"{READ_DAYS} FOR UPDATE"
SET_DAYS = "UPDATE control.teams SET text_days = :days WHERE id = :team_id"

LIST_APPLICATIONS = """
SELECT id, name, owner_user_id AS owner_id, keeps_texts, text_readers
FROM control.applications WHERE team_id = :team_id ORDER BY name
"""
LOCK_APPLICATION = """
SELECT id, name, owner_user_id AS owner_id, keeps_texts, text_readers
FROM control.applications WHERE team_id = :team_id AND id = :id FOR UPDATE
"""
SET_APPLICATION = """
UPDATE control.applications SET keeps_texts = :keeps_texts, text_readers = :text_readers
WHERE team_id = :team_id AND id = :id
"""

TEAMS_WITH_FEWER_DAYS = "SELECT id, text_days FROM control.teams WHERE text_days < 7"
FORGET_TEXTS = "SELECT telemetry.forget_texts(:team_id, :days)"


async def read_days(connection: AsyncConnection, team_id: UUID, *, is_for_a_change: bool = False) -> int:
    question = LOCK_DAYS if is_for_a_change else READ_DAYS
    days: int = (await connection.execute(text(question), {"team_id": team_id})).scalar_one()
    return days


async def set_days(connection: AsyncConnection, team_id: UUID, days: int) -> None:
    await connection.execute(text(SET_DAYS), {"team_id": team_id, "days": days})


async def list_applications(connection: AsyncConnection, team_id: UUID) -> list[ApplicationTexts]:
    rows = await connection.execute(text(LIST_APPLICATIONS), {"team_id": team_id})
    return [ApplicationTexts(**row) for row in rows.mappings()]


async def lock_application(connection: AsyncConnection, team_id: UUID, application_id: UUID) -> ApplicationTexts | None:
    rows = await connection.execute(text(LOCK_APPLICATION), {"team_id": team_id, "id": application_id})
    row = rows.mappings().one_or_none()
    return None if row is None else ApplicationTexts(**row)


async def set_application(
    connection: AsyncConnection, team_id: UUID, application_id: UUID, *, keeps_texts: bool, text_readers: Readers
) -> None:
    values = {"team_id": team_id, "id": application_id, "keeps_texts": keeps_texts, "text_readers": text_readers}
    await connection.execute(text(SET_APPLICATION), values)


async def list_teams_with_fewer_days(connection: AsyncConnection) -> list[tuple[UUID, int]]:
    return [(row.id, row.text_days) for row in await connection.execute(text(TEAMS_WITH_FEWER_DAYS))]


async def forget_texts(traces: AsyncConnection, team_id: UUID, days: int) -> int:
    """How many texts were deleted."""
    gone: int = (await traces.execute(text(FORGET_TEXTS), {"team_id": team_id, "days": days})).scalar_one()
    return gone
