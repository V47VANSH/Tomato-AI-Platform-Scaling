"""Accounts at providers, their models and prices. A team sees and changes its own, the Platform team sees all."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.provider_accounts import DataLevel, Format, ModelKind, NewAccount, NewModel, NewPrice


class Price(BaseModel):
    input_micro_inr_per_mtok: int
    output_micro_inr_per_mtok: int
    cache_read_micro_inr_per_mtok: int | None  # None: the same as the rest of the input
    cache_write_micro_inr_per_mtok: int | None
    call_micro_inr: int  # for one call of a web service. 0 for a model
    source_url: str
    effective_from: datetime


class ModelInAccount(BaseModel):
    id: UUID
    name: str  # what callers send
    kind: ModelKind
    upstream_name: str  # what the provider calls it
    supports_tools: bool
    supports_json_schema: bool
    context_window: int
    quality: float | None  # between 0 and 1. None: nobody has judged it yet
    is_slow: bool  # a note from an admin
    enabled: bool
    is_approved: bool
    prices: list[Price]  # the newest first


class ProviderAccount(BaseModel):
    id: UUID
    team_id: UUID  # whose it is
    team: str
    name: str
    vendor: str | None  # which provider of the known ones
    format: Format
    base_url: str
    data_level: DataLevel  # the most sensitive data that may be sent there
    header_names: list[str]  # the values are never shown
    has_credential: bool  # whether we store a key, which is never shown either
    credential_env: str | None  # the variable with its key, for an account from the installation
    is_custom: bool  # somebody added it in the console
    is_test: bool
    enabled: bool
    is_approved: bool  # False: only the Platform team can try it, and only if it is its own
    prepared_by: UUID | None  # this person cannot approve it
    preparer: str | None
    waiting_request: UUID | None  # asks for the approval of whatever is not approved yet
    models: list[ModelInAccount]


@dataclass(frozen=True)
class State:
    """What decides whether an account can be changed."""

    name: str
    base_url: str
    has_credential: bool
    header_names: list[str]
    is_custom: bool
    enabled: bool
    is_approved: bool
    is_waiting: bool  # somebody has asked for its approval, and nobody has decided yet
    data_level: DataLevel
    format: Format
    has_models: bool


@dataclass(frozen=True)
class ModelState:
    account_id: UUID
    name: str
    kind: ModelKind
    enabled: bool
    quality: float | None
    is_slow: bool
    is_approved: bool


READ = """
SELECT providers.id, providers.team_id, control.name_of('team', providers.team_id) AS team, providers.name,
  providers.vendor, providers.kind AS format, providers.base_url, providers.data_level, providers.header_names,
  providers.has_credential, providers.credential_env, providers.is_custom, providers.is_test, providers.enabled,
  providers.is_approved, providers.prepared_by, preparers.display_name AS preparer, requests.id AS waiting_request,
  coalesce((
    SELECT jsonb_agg(jsonb_build_object(
      'id', models.id, 'name', models.alias, 'kind', models.kind, 'upstream_name', models.upstream_name,
      'supports_tools', models.supports_tools, 'supports_json_schema', models.supports_json_schema,
      'context_window', models.context_window, 'quality', models.quality_score, 'is_slow', models.is_slow,
      'enabled', models.enabled, 'is_approved', models.is_approved,
      'prices', coalesce((
        SELECT jsonb_agg(jsonb_build_object(
          'input_micro_inr_per_mtok', input_micro_inr_per_mtok,
          'output_micro_inr_per_mtok', output_micro_inr_per_mtok,
          'cache_read_micro_inr_per_mtok', cache_read_micro_inr_per_mtok,
          'cache_write_micro_inr_per_mtok', cache_write_micro_inr_per_mtok, 'call_micro_inr', call_micro_inr,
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
"""
LIST_OF_TEAM = f"{READ} WHERE providers.team_id = :team_id ORDER BY providers.is_test, providers.name"
LIST_OF_ALL = f"{READ} ORDER BY providers.is_test, team, providers.name"

# FOR UPDATE: whoever changes it, asks for its approval or decides about it waits here for the others.
LOCK = """
SELECT name, base_url, has_credential, header_names, is_custom, enabled, is_approved, data_level,
  kind AS format, EXISTS (SELECT FROM control.models WHERE provider_id = providers.id) AS has_models,
  EXISTS (
    SELECT FROM control.change_requests WHERE kind = 'endpoint' AND subject = providers.id::text AND status = 'waiting'
  ) AS is_waiting
FROM control.providers WHERE id = :account_id AND team_id = :team_id FOR UPDATE
"""
LOCK_MODEL = """
SELECT provider_id AS account_id, alias AS name, kind, enabled, quality_score::float AS quality, is_slow, is_approved
FROM control.models WHERE id = :model_id FOR UPDATE
"""
# What a second person has to look at, with the newest price of each model.
READ_WAITING_MODELS = """
SELECT DISTINCT ON (models.alias) models.alias AS name, models.kind, models.upstream_name, models.supports_tools,
  models.supports_json_schema, models.context_window, prices.input_micro_inr_per_mtok,
  prices.output_micro_inr_per_mtok, prices.cache_read_micro_inr_per_mtok, prices.cache_write_micro_inr_per_mtok,
  prices.call_micro_inr, prices.usd_inr_rate, prices.source_url AS price_source
FROM control.models JOIN control.model_prices AS prices ON prices.model_id = models.id
WHERE models.provider_id = :account_id AND NOT models.is_approved
ORDER BY models.alias, prices.effective_from DESC
"""
READ_NEW_ACCOUNT = """
SELECT vendor, kind AS format, base_url, data_level, header_names FROM control.providers WHERE id = :account_id
"""

ADD = """
INSERT INTO control.providers (
  team_id, name, vendor, kind, base_url, data_level, header_names, headers_ciphertext, credential_ciphertext,
  is_custom, prepared_by
) VALUES (
  :team_id, :name, :vendor, :format, :base_url, :data_level, :header_names, :headers, :credential, true, :person_id
) RETURNING id
"""
CHANGE = """
UPDATE control.providers
SET kind = :format, base_url = :base_url, data_level = :data_level, prepared_by = :person_id, enabled = true
WHERE id = :account_id
"""
# A key from the console takes the place of one from a variable.
SET_CREDENTIAL = """
UPDATE control.providers SET credential_ciphertext = :credential, credential_env = NULL WHERE id = :account_id
"""
SET_HEADERS = """
UPDATE control.providers SET header_names = :header_names, headers_ciphertext = :headers WHERE id = :account_id
"""
SWITCH = "UPDATE control.providers SET enabled = :enabled WHERE id = :account_id"
SET_DATA_LEVEL = "UPDATE control.providers SET data_level = :data_level WHERE id = :account_id"

ADD_MODEL = """
INSERT INTO control.models (
  provider_id, alias, kind, upstream_name, supports_tools, supports_json_schema, context_window, prepared_by
) VALUES (
  :account_id, :alias, :kind, :upstream_name, :supports_tools, :supports_json_schema, :context_window, :person_id
)
ON CONFLICT (alias) DO NOTHING
RETURNING id
"""
CHANGE_MODEL = """
UPDATE control.models SET kind = :kind, upstream_name = :upstream_name, supports_tools = :supports_tools,
  supports_json_schema = :supports_json_schema, context_window = :context_window, prepared_by = :person_id,
  enabled = true
WHERE id = :model_id
"""
SWITCH_MODEL = """
UPDATE control.models SET enabled = :enabled, quality_score = :quality, is_slow = :is_slow WHERE id = :model_id
"""
ADD_PRICE = """
INSERT INTO control.model_prices (
  model_id, input_micro_inr_per_mtok, output_micro_inr_per_mtok, cache_read_micro_inr_per_mtok,
  cache_write_micro_inr_per_mtok, call_micro_inr, usd_inr_rate, source_url, effective_from
) VALUES (:model_id, :input, :output, :cache_read, :cache_write, :call, :usd_inr_rate, :source_url, now())
"""

IS_NAME_TAKEN = "SELECT control.is_account_name_taken(:name)"

# A decision. "is_custom": what the installation added needs no approval, and cannot get one.
PREPARED_BY = """
SELECT EXISTS (
  SELECT FROM control.providers WHERE id = :account_id AND NOT is_approved AND prepared_by = :person_id
) OR EXISTS (
  SELECT FROM control.models WHERE provider_id = :account_id AND NOT is_approved AND prepared_by = :person_id
)
"""
APPROVE = """
UPDATE control.providers SET approved_by = :person_id, enabled = true WHERE id = :account_id AND NOT is_approved
"""
APPROVE_MODELS = """
UPDATE control.models SET approved_by = :person_id WHERE provider_id = :account_id AND NOT is_approved
"""
REFUSE = "UPDATE control.providers SET enabled = false WHERE id = :account_id AND NOT is_approved"
REFUSE_MODELS = "UPDATE control.models SET enabled = false WHERE provider_id = :account_id AND NOT is_approved"
TAKE_BACK_APPROVAL = "UPDATE control.providers SET approved_by = NULL WHERE id = :account_id"
TAKE_BACK_MODELS = "UPDATE control.models SET approved_by = NULL WHERE provider_id = :account_id"


async def list_of_team(connection: AsyncConnection, team_id: UUID) -> list[ProviderAccount]:
    rows = await connection.execute(text(LIST_OF_TEAM), {"team_id": team_id})
    return [ProviderAccount(**row) for row in rows.mappings()]


async def list_of_all_teams(connection: AsyncConnection) -> list[ProviderAccount]:
    return [ProviderAccount(**row) for row in (await connection.execute(text(LIST_OF_ALL))).mappings()]


async def lock(connection: AsyncConnection, account_id: UUID, team_id: UUID) -> State | None:
    """Read it, and keep everybody else from changing it until we are done. None: this team has no such account."""
    values = {"account_id": account_id, "team_id": team_id}
    row = (await connection.execute(text(LOCK), values)).mappings().one_or_none()
    return None if row is None else State(**row)


async def lock_model(connection: AsyncConnection, model_id: UUID) -> ModelState | None:
    row = (await connection.execute(text(LOCK_MODEL), {"model_id": model_id})).mappings().one_or_none()
    return None if row is None else ModelState(**row)


async def read_new_account(connection: AsyncConnection, account_id: UUID) -> NewAccount:
    row = (await connection.execute(text(READ_NEW_ACCOUNT), {"account_id": account_id})).mappings().one()
    return NewAccount(**row)


async def read_waiting_models(connection: AsyncConnection, account_id: UUID) -> list[NewModel]:
    rows = await connection.execute(text(READ_WAITING_MODELS), {"account_id": account_id})
    return [NewModel(**row) for row in rows.mappings()]


async def is_name_taken(connection: AsyncConnection, name: str) -> bool:
    return bool((await connection.execute(text(IS_NAME_TAKEN), {"name": name})).scalar_one())


async def add(
    connection: AsyncConnection,
    team_id: UUID,
    name: str,
    wish: NewAccount,
    person_id: UUID,
    *,
    credential: str | None,
    headers: str | None,
) -> UUID:
    """credential, headers: sealed. None: there is none."""
    values = {"team_id": team_id, "name": name, "person_id": person_id, "credential": credential, "headers": headers}
    account_id: UUID = (await connection.execute(text(ADD), {**wish.model_dump(), **values})).scalar_one()
    return account_id


async def change(connection: AsyncConnection, account_id: UUID, wish: NewAccount, person_id: UUID) -> None:
    await connection.execute(text(CHANGE), {**wish.model_dump(), "account_id": account_id, "person_id": person_id})


async def set_credential(connection: AsyncConnection, account_id: UUID, credential: str | None) -> None:
    """credential: sealed. None: the server needs none."""
    await connection.execute(text(SET_CREDENTIAL), {"account_id": account_id, "credential": credential})


async def set_headers(connection: AsyncConnection, account_id: UUID, names: Sequence[str], headers: str | None) -> None:
    values = {"account_id": account_id, "header_names": list(names), "headers": headers}
    await connection.execute(text(SET_HEADERS), values)


async def switch(connection: AsyncConnection, account_id: UUID, *, enabled: bool) -> None:
    await connection.execute(text(SWITCH), {"account_id": account_id, "enabled": enabled})


async def set_data_level(connection: AsyncConnection, account_id: UUID, data_level: DataLevel) -> None:
    await connection.execute(text(SET_DATA_LEVEL), {"account_id": account_id, "data_level": data_level})


async def add_model(connection: AsyncConnection, account_id: UUID, wish: NewModel, person_id: UUID) -> UUID | None:
    """wish.name: with the account in front. Return None if there is a model with this name already."""
    values = {**wish.model_dump(), "alias": wish.name, "account_id": account_id, "person_id": person_id}
    model_id: UUID | None = (await connection.execute(text(ADD_MODEL), values)).scalar_one_or_none()
    if model_id is not None:
        await add_price(connection, model_id, wish)
    return model_id


async def change_model(connection: AsyncConnection, model_id: UUID, wish: NewModel, person_id: UUID) -> None:
    values = {**wish.model_dump(), "model_id": model_id, "person_id": person_id}
    await connection.execute(text(CHANGE_MODEL), values)
    await add_price(connection, model_id, wish)


async def switch_model(
    connection: AsyncConnection, model_id: UUID, *, enabled: bool, quality: float | None, is_slow: bool
) -> None:
    values = {"model_id": model_id, "enabled": enabled, "quality": quality, "is_slow": is_slow}
    await connection.execute(text(SWITCH_MODEL), values)


async def add_price(connection: AsyncConnection, model_id: UUID, price: NewPrice) -> None:
    """From now on. Old prices stay, so that old costs can be explained."""
    values = {
        "model_id": model_id,
        "input": price.input_micro_inr_per_mtok,
        "output": price.output_micro_inr_per_mtok,
        "cache_read": price.cache_read_micro_inr_per_mtok,
        "cache_write": price.cache_write_micro_inr_per_mtok,
        "call": price.call_micro_inr,
        "usd_inr_rate": price.usd_inr_rate,
        "source_url": price.price_source,
    }
    await connection.execute(text(ADD_PRICE), values)


async def has_prepared(connection: AsyncConnection, account_id: UUID, person_id: UUID) -> bool:
    """Whether this person wrote any of what is not approved yet."""
    values = {"account_id": account_id, "person_id": person_id}
    return bool((await connection.execute(text(PREPARED_BY), values)).scalar_one())


async def approve(connection: AsyncConnection, account_id: UUID, person_id: UUID) -> None:
    """The account and all of its models that still wait."""
    values = {"account_id": account_id, "person_id": person_id}
    await connection.execute(text(APPROVE), values)
    await connection.execute(text(APPROVE_MODELS), values)


async def refuse(connection: AsyncConnection, account_id: UUID) -> None:
    """Nobody can use what was refused, not even the Platform team, until somebody changes it."""
    await connection.execute(text(REFUSE), {"account_id": account_id})
    await connection.execute(text(REFUSE_MODELS), {"account_id": account_id})


async def take_back_approval(connection: AsyncConnection, account_id: UUID) -> None:
    """Also of its models, so that whoever approves it again looks at all of them."""
    await connection.execute(text(TAKE_BACK_APPROVAL), {"account_id": account_id})
    await connection.execute(text(TAKE_BACK_MODELS), {"account_id": account_id})
