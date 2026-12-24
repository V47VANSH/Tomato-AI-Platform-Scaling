"""Custom models. Each is a provider with one model, and both have the same name."""

from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.custom_models import CustomModel


class Preparation(BaseModel):
    """A custom model, and how far it is."""

    model: CustomModel
    prepared_by: UUID
    is_approved: bool
    is_waiting: bool  # somebody has asked for its approval, and nobody has decided yet
    has_credential: bool


# FOR UPDATE: whoever changes it, asks for its approval or decides about it waits here for the others.
LOCK = "SELECT id FROM control.providers WHERE id = :provider_id AND is_custom FOR UPDATE"

READ = """
SELECT providers.name, providers.base_url, models.upstream_name, models.supports_tools, models.supports_json_schema,
  models.context_window, prices.input_micro_inr_per_mtok, prices.output_micro_inr_per_mtok,
  prices.source_url AS price_source, providers.prepared_by, providers.is_approved,
  providers.credential_ciphertext IS NOT NULL AS has_credential,
  EXISTS (
    SELECT FROM control.change_requests
    WHERE kind = 'endpoint' AND subject = providers.id::text AND status = 'waiting'
  ) AS is_waiting
FROM control.providers
JOIN control.models ON models.provider_id = providers.id
JOIN control.model_prices AS prices ON prices.model_id = models.id
WHERE providers.id = :provider_id
ORDER BY prices.effective_from DESC
LIMIT 1
"""

# A route with this name would be hidden by the model, whichever team it belongs to.
IS_NAME_TAKEN = """
SELECT EXISTS (SELECT FROM control.providers WHERE name = :name AND id IS DISTINCT FROM cast(:except_for AS uuid))
  OR EXISTS (SELECT FROM control.models WHERE alias = :name AND provider_id IS DISTINCT FROM cast(:except_for AS uuid))
  OR EXISTS (SELECT FROM control.routes WHERE name = :name)
"""

ADD_PROVIDER = """
INSERT INTO control.providers (name, kind, base_url, credential_ciphertext, is_custom, prepared_by)
VALUES (:name, 'openai_format', :base_url, :credential, true, :prepared_by)
RETURNING id
"""
ADD_MODEL = """
INSERT INTO control.models (
  provider_id, alias, upstream_name, supports_tools, supports_json_schema, context_window
) VALUES (:provider_id, :name, :upstream_name, :supports_tools, :supports_json_schema, :context_window)
"""

CHANGE_PROVIDER = """
UPDATE control.providers SET name = :name, base_url = :base_url, prepared_by = :prepared_by, enabled = true
WHERE id = :provider_id
"""
CHANGE_MODEL = """
UPDATE control.models SET alias = :name, upstream_name = :upstream_name, supports_tools = :supports_tools,
  supports_json_schema = :supports_json_schema, context_window = :context_window
WHERE provider_id = :provider_id
"""
SET_CREDENTIAL = "UPDATE control.providers SET credential_ciphertext = :credential WHERE id = :provider_id"

ADD_PRICE = """
INSERT INTO control.model_prices (
  model_id, input_micro_inr_per_mtok, output_micro_inr_per_mtok, source_url, effective_from
) SELECT id, :input_micro_inr_per_mtok, :output_micro_inr_per_mtok, :price_source, now()
FROM control.models WHERE provider_id = :provider_id
"""

APPROVE = "UPDATE control.providers SET approved_by = :approved_by, enabled = true WHERE id = :provider_id"
SWITCH_OFF = "UPDATE control.providers SET enabled = false WHERE id = :provider_id"


async def lock(connection: AsyncConnection, provider_id: UUID) -> Preparation | None:
    """Read it, and keep everybody else from changing it until we are done. None: there is no such custom model."""
    values = {"provider_id": provider_id}
    if (await connection.execute(text(LOCK), values)).scalar_one_or_none() is None:
        return None
    row = (await connection.execute(text(READ), values)).mappings().one()
    return Preparation(model=CustomModel(**row), **{key: row[key] for key in Preparation.model_fields if key in row})


async def is_name_taken(connection: AsyncConnection, name: str, except_for: UUID | None) -> bool:
    values = {"name": name, "except_for": except_for}
    return bool((await connection.execute(text(IS_NAME_TAKEN), values)).scalar_one())


async def add(connection: AsyncConnection, wish: CustomModel, credential: str | None, prepared_by: UUID) -> UUID:
    """credential: sealed. None: the server needs none."""
    values = {**wish.model_dump(), "credential": credential, "prepared_by": prepared_by}
    provider_id: UUID = (await connection.execute(text(ADD_PROVIDER), values)).scalar_one()
    await connection.execute(text(ADD_MODEL), {**values, "provider_id": provider_id})
    await add_price(connection, provider_id, wish)
    return provider_id


async def change(connection: AsyncConnection, provider_id: UUID, wish: CustomModel, prepared_by: UUID) -> None:
    values = {**wish.model_dump(), "provider_id": provider_id, "prepared_by": prepared_by}
    await connection.execute(text(CHANGE_PROVIDER), values)
    await connection.execute(text(CHANGE_MODEL), values)


async def add_price(connection: AsyncConnection, provider_id: UUID, wish: CustomModel) -> None:
    """From now on. Old prices stay, so that old costs can be explained."""
    await connection.execute(text(ADD_PRICE), {**wish.model_dump(), "provider_id": provider_id})


async def set_credential(connection: AsyncConnection, provider_id: UUID, credential: str | None) -> None:
    """credential: sealed. None: the server needs none."""
    await connection.execute(text(SET_CREDENTIAL), {"provider_id": provider_id, "credential": credential})


async def approve(connection: AsyncConnection, provider_id: UUID, approved_by: UUID) -> None:
    """From now on every team may use it."""
    await connection.execute(text(APPROVE), {"provider_id": provider_id, "approved_by": approved_by})


async def switch_off(connection: AsyncConnection, provider_id: UUID) -> None:
    await connection.execute(text(SWITCH_OFF), {"provider_id": provider_id})
