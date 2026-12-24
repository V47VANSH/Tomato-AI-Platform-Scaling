"""All providers with their models and prices, for the Platform team."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


class Price(BaseModel):
    input_micro_inr_per_mtok: int
    output_micro_inr_per_mtok: int
    source_url: str
    effective_from: datetime


class ModelOfProvider(BaseModel):
    id: UUID
    name: str  # what callers send
    upstream_name: str  # what the provider calls it
    supports_tools: bool
    supports_json_schema: bool
    context_window: int
    quality: float | None
    enabled: bool
    prices: list[Price]  # the newest first


class Provider(BaseModel):
    id: UUID
    name: str
    base_url: str
    is_custom: bool
    is_test: bool
    enabled: bool
    credential: str | None  # the name of the variable that holds its key, "stored" for an encrypted one, or None
    is_approved: bool  # False: a custom model that only the Platform team can try so far
    prepared_by: UUID | None  # of a custom model. This person cannot approve it
    preparer: str | None
    waiting_request: UUID | None  # asks for its approval
    models: list[ModelOfProvider]


LIST_PROVIDERS = """
SELECT providers.id, providers.name, providers.base_url, providers.is_custom, providers.is_test, providers.enabled,
  CASE WHEN providers.credential_ciphertext IS NOT NULL THEN 'stored' ELSE providers.credential_env END AS credential,
  providers.is_approved, providers.prepared_by, preparers.display_name AS preparer, requests.id AS waiting_request,
  coalesce((
    SELECT jsonb_agg(jsonb_build_object(
      'id', models.id, 'name', models.alias, 'upstream_name', models.upstream_name,
      'supports_tools', models.supports_tools, 'supports_json_schema', models.supports_json_schema,
      'context_window', models.context_window, 'quality', models.quality_score, 'enabled', models.enabled,
      'prices', coalesce((
        SELECT jsonb_agg(jsonb_build_object(
          'input_micro_inr_per_mtok', input_micro_inr_per_mtok,
          'output_micro_inr_per_mtok', output_micro_inr_per_mtok,
          'source_url', source_url, 'effective_from', effective_from
        ) ORDER BY effective_from DESC)
        FROM control.model_prices WHERE model_id = models.id
      ), '[]')
    ) ORDER BY models.alias)
    FROM control.models WHERE models.provider_id = providers.id
  ), '[]') AS models
FROM control.providers
LEFT JOIN control.users AS preparers ON preparers.id = providers.prepared_by
LEFT JOIN control.change_requests AS requests
  ON requests.kind = 'endpoint' AND requests.subject = providers.id::text AND requests.status = 'waiting'
ORDER BY providers.is_test, providers.is_custom, providers.name
"""

LOCK_PROVIDER = "SELECT enabled, is_custom FROM control.providers WHERE id = :provider_id FOR UPDATE"
SWITCH_PROVIDER = "UPDATE control.providers SET enabled = :enabled WHERE id = :provider_id"

LOCK_MODEL = """
SELECT alias AS name, enabled, quality_score::float AS quality FROM control.models WHERE id = :model_id FOR UPDATE
"""
CHANGE_MODEL = "UPDATE control.models SET enabled = :enabled, quality_score = :quality WHERE id = :model_id"

ADD_PRICE = """
INSERT INTO control.model_prices (
  model_id, input_micro_inr_per_mtok, output_micro_inr_per_mtok, source_url, effective_from
) VALUES (:model_id, :input, :output, :source_url, now())
"""


class ModelState(BaseModel):
    name: str
    enabled: bool
    quality: float | None


async def list_providers(connection: AsyncConnection) -> list[Provider]:
    return [Provider(**row) for row in (await connection.execute(text(LIST_PROVIDERS))).mappings()]


async def lock_provider(connection: AsyncConnection, provider_id: UUID) -> tuple[bool, bool] | None:
    """Whether it is enabled, and whether it is a custom one."""
    row = (await connection.execute(text(LOCK_PROVIDER), {"provider_id": provider_id})).one_or_none()
    return None if row is None else (row.enabled, row.is_custom)


async def switch_provider(connection: AsyncConnection, provider_id: UUID, *, enabled: bool) -> None:
    await connection.execute(text(SWITCH_PROVIDER), {"provider_id": provider_id, "enabled": enabled})


async def lock_model(connection: AsyncConnection, model_id: UUID) -> ModelState | None:
    row = (await connection.execute(text(LOCK_MODEL), {"model_id": model_id})).mappings().one_or_none()
    return None if row is None else ModelState(**row)


async def change_model(connection: AsyncConnection, model_id: UUID, *, enabled: bool, quality: float | None) -> None:
    await connection.execute(text(CHANGE_MODEL), {"model_id": model_id, "enabled": enabled, "quality": quality})


async def add_price(
    connection: AsyncConnection, model_id: UUID, input_price: int, output_price: int, source_url: str
) -> None:
    values = {"model_id": model_id, "input": input_price, "output": output_price, "source_url": source_url}
    await connection.execute(text(ADD_PRICE), values)
