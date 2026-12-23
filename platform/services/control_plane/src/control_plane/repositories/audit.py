"""Add to the audit log. Always in the same transaction as the change it describes."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic_core import to_json
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


@dataclass(frozen=True)
class Actor:
    """Who did it."""

    kind: Literal["person", "application", "agent", "service"]
    id: str


APPEND = """
SELECT audit.append(
  p_action => :action, p_team => :team, p_actor_kind => :actor_kind, p_actor_id => :actor_id,
  p_entity => :entity, p_entity_id => :entity_id, p_after => cast(:after AS jsonb),
  p_source_ip => cast(:caller_address AS inet)
)
"""


async def record(
    connection: AsyncConnection,
    actor: Actor,
    action: str,
    entity: str,
    entity_id: UUID,
    after: dict[str, object],
    team: UUID | None = None,
    caller_address: str | None = None,
) -> None:
    """after: what the row looks like now. Never put a key or its hash into it. team: whose log it belongs to."""
    values = {
        "action": action,
        "team": team,
        "actor_kind": actor.kind,
        "actor_id": actor.id,
        "entity": entity,
        "entity_id": str(entity_id),
        "after": to_json(after).decode(),
        "caller_address": caller_address,
    }
    await connection.execute(text(APPEND), values)
