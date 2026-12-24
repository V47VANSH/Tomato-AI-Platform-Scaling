"""Add to the audit log. Always in the same transaction as the change it describes."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic_core import to_json
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection
from tomato_common.tracing import current_trace_id


@dataclass(frozen=True)
class Actor:
    """Who did it."""

    kind: Literal["person", "application", "agent", "service"]
    id: str


APPEND = """
SELECT audit.append(
  p_action => :action, p_team => :team, p_actor_kind => :actor_kind, p_actor_id => :actor_id,
  p_entity => :entity, p_entity_id => :entity_id, p_before => cast(:before AS jsonb), p_after => cast(:after AS jsonb),
  p_request_id => cast(:request_id AS uuid), p_source_ip => cast(:caller_address AS inet)
)
"""


async def record(
    connection: AsyncConnection,
    actor: Actor,
    action: str,
    entity: str,
    entity_id: UUID | str,
    after: Mapping[str, object] | None,
    team: UUID | None = None,
    caller_address: str | None = None,
    before: Mapping[str, object] | None = None,
) -> None:
    """after: what the row looks like now. Never put a key or its hash into it. team: whose log it belongs to.

    The entry gets the id of the request, which is also in every log line of it.
    """
    values = {
        "action": action,
        "team": team,
        "actor_kind": actor.kind,
        "actor_id": actor.id,
        "entity": entity,
        "entity_id": str(entity_id),
        "before": None if before is None else to_json(before).decode(),
        "after": None if after is None else to_json(after).decode(),
        "request_id": current_trace_id.get(),
        "caller_address": caller_address,
    }
    await connection.execute(text(APPEND), values)
