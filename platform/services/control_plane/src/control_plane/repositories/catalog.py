"""Add providers, models, prices and shared routes that do not exist yet."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

# "ON CONFLICT DO NOTHING": if the name exists, nothing happens and no id comes back.
ADD_PROVIDER = """
INSERT INTO control.providers (name, vendor, kind, base_url, credential_env, is_test)
VALUES (:name, :vendor, 'openai_format', :base_url, :credential_env, :is_test)
ON CONFLICT (name) DO NOTHING
RETURNING id
"""

ADD_MODEL = """
INSERT INTO control.models (
  provider_id, alias, kind, upstream_name, supports_tools, supports_json_schema, context_window, is_slow
) VALUES (:provider_id, :name, :kind, :upstream_name, :supports_tools, :supports_json_schema, :context_window,
  :is_slow)
ON CONFLICT (alias) DO NOTHING
RETURNING id
"""

ADD_PRICE = """
INSERT INTO control.model_prices (
  model_id, input_micro_inr_per_mtok, output_micro_inr_per_mtok, usd_inr_rate, source_url, effective_from
) VALUES (:model_id, :input, :output, :usd_inr_rate, :source_url, now())
RETURNING id
"""

ADD_ROUTE = """
INSERT INTO control.routes (name, strategy) VALUES (:name, :strategy)
ON CONFLICT (team_id, name) DO NOTHING
RETURNING id
"""

ADD_TARGET = """
INSERT INTO control.route_targets (route_id, model_id, position)
SELECT :route_id, id, :position FROM control.models WHERE alias = :model
"""


async def add(connection: AsyncConnection, statement: str, values: dict[str, object]) -> UUID | None:
    """Return the id of the new row, or None if it existed already."""
    new_id: UUID | None = (await connection.execute(text(statement), values)).scalar_one_or_none()
    return new_id


async def find_provider(connection: AsyncConnection, name: str) -> UUID | None:
    """Return None if a custom model has taken the name. Its server is not the one that the catalog means."""
    query = text("SELECT id FROM control.providers WHERE name = :name AND NOT is_custom")
    found: UUID | None = (await connection.execute(query, {"name": name})).scalar_one_or_none()
    return found


async def add_target(connection: AsyncConnection, route_id: UUID, position: int, model: str) -> None:
    await connection.execute(text(ADD_TARGET), {"route_id": route_id, "position": position, "model": model})
