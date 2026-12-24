"""Routes, and the models they choose between."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

Strategy = Literal["cheapest", "fastest", "best_quality", "weighted"]


class Model(BaseModel):
    id: UUID
    name: str  # what callers send
    provider: str
    is_custom: bool
    is_approved: bool  # False: a custom model that only the Platform team can try so far
    supports_tools: bool
    supports_json_schema: bool
    context_window: int
    quality: float | None
    input_micro_inr_per_mtok: int
    output_micro_inr_per_mtok: int
    price_source: str
    price_since: datetime


class Target(BaseModel):
    model_id: UUID
    model: str
    provider: str
    weight: int
    is_usable: bool  # False: the model or its provider is switched off. The gateway leaves it out


class Route(BaseModel):
    id: UUID
    name: str
    is_shared: bool
    is_default: bool  # what this team gets when a request names no route
    strategy: Strategy
    targets: list[Target]


# DISTINCT ON keeps the first row of each model, and that is its newest price.
# The models of the mock provider are only for test teams. The Platform team also sees what it is preparing.
LIST_MODELS = """
SELECT * FROM (
  SELECT DISTINCT ON (models.id)
    models.id, models.alias AS name, providers.name AS provider, providers.is_custom, providers.is_approved,
    models.supports_tools, models.supports_json_schema, models.context_window, models.quality_score::float AS quality,
    prices.input_micro_inr_per_mtok, prices.output_micro_inr_per_mtok, prices.source_url AS price_source,
    prices.effective_from AS price_since
  FROM control.models
  JOIN control.providers ON providers.id = models.provider_id
  JOIN control.model_prices AS prices ON prices.model_id = models.id AND prices.effective_from <= now()
  WHERE models.enabled AND providers.enabled AND providers.is_test = :of_mock_provider
    AND (providers.is_approved OR cast(:team_id AS uuid) = control.platform_team())
  ORDER BY models.id, prices.effective_from DESC
) AS usable
ORDER BY provider, name
"""

IS_TEST_TEAM = "SELECT is_eval FROM control.teams WHERE id = :team_id"

ROUTES = """
SELECT routes.id, routes.name, routes.team_id IS NULL AS is_shared, routes.strategy,
  coalesce(jsonb_agg(
    jsonb_build_object(
      'model_id', models.id, 'model', models.alias, 'provider', providers.name, 'weight', targets.weight,
      'is_usable', models.enabled AND providers.enabled
    ) ORDER BY targets.position
  ) FILTER (WHERE models.id IS NOT NULL), '[]') AS targets,
  coalesce(bool_and(providers.is_test), false) AS is_test
FROM control.routes
LEFT JOIN control.route_targets AS targets ON targets.route_id = routes.id
LEFT JOIN control.models ON models.id = targets.model_id
LEFT JOIN control.providers ON providers.id = models.provider_id
"""

# "IS NOT DISTINCT FROM": there may be no default route at all, and then the answer has to be "no" and not "unknown".
LIST_ROUTES = f"""
SELECT found.id, found.name, found.is_shared, found.strategy, found.targets,
  found.id IS NOT DISTINCT FROM coalesce(teams.default_route_id, shared.id) AS is_default
FROM ({ROUTES} WHERE routes.team_id = :team_id OR routes.team_id IS NULL GROUP BY routes.id) AS found
JOIN control.teams ON teams.id = :team_id
LEFT JOIN control.routes AS shared ON shared.team_id IS NULL AND shared.name = 'default'
WHERE NOT found.is_shared OR found.is_test = teams.is_eval OR found.id = teams.default_route_id
ORDER BY found.is_shared, found.name
"""  # noqa: S608  both parts are written in this file

LIST_SHARED_ROUTES = f"""
SELECT found.id, found.name, found.is_shared, found.strategy, found.targets, found.name = 'default' AS is_default
FROM ({ROUTES} WHERE routes.team_id IS NULL GROUP BY routes.id) AS found
ORDER BY found.name
"""  # noqa: S608

# "IS NOT DISTINCT FROM": an empty owner means the routes that all teams share.
BELONGS_TO = "team_id IS NOT DISTINCT FROM cast(:owner AS uuid)"

LOCK_ROUTE = f"SELECT id FROM control.routes WHERE id = :route_id AND {BELONGS_TO} FOR UPDATE"  # noqa: S608

IS_NAME_TAKEN = f"""
SELECT EXISTS (
  SELECT FROM control.routes WHERE name = :name AND {BELONGS_TO} AND id IS DISTINCT FROM cast(:except_for AS uuid)
)
"""  # noqa: S608

IS_MODEL = "SELECT EXISTS (SELECT FROM control.models WHERE alias = :name)"

ADD_ROUTE = "INSERT INTO control.routes (team_id, name, strategy) VALUES (:owner, :name, :strategy) RETURNING id"
CHANGE_ROUTE = "UPDATE control.routes SET name = :name, strategy = :strategy WHERE id = :route_id"
REMOVE_ROUTE = "DELETE FROM control.routes WHERE id = :route_id"
REMOVE_TARGETS = "DELETE FROM control.route_targets WHERE route_id = :route_id"

# The order of the list is the order of the fallback.
ADD_TARGETS = """
INSERT INTO control.route_targets (route_id, team_id, model_id, weight, position)
SELECT :route_id, :owner, wished.*
FROM unnest(cast(:models AS uuid[]), cast(:weights AS smallint[])) WITH ORDINALITY AS wished
"""

COUNT_DEFAULTS = "SELECT count(*) FROM control.teams WHERE default_route_id = :route_id"
SET_DEFAULT_ROUTE = "UPDATE control.teams SET default_route_id = :route_id WHERE id = :team_id"


async def list_models(connection: AsyncConnection, team_id: UUID | None) -> list[Model]:
    """The models that this team can use. None: those for real teams."""
    of_mock_provider = False
    if team_id is not None:
        of_mock_provider = (await connection.execute(text(IS_TEST_TEAM), {"team_id": team_id})).scalar_one()
    rows = await connection.execute(text(LIST_MODELS), {"of_mock_provider": of_mock_provider, "team_id": team_id})
    return [Model(**row) for row in rows.mappings()]


async def list_routes(connection: AsyncConnection, team_id: UUID) -> list[Route]:
    rows = await connection.execute(text(LIST_ROUTES), {"team_id": team_id})
    return [Route(**row) for row in rows.mappings()]


async def list_shared_routes(connection: AsyncConnection) -> list[Route]:
    return [Route(**row) for row in (await connection.execute(text(LIST_SHARED_ROUTES))).mappings()]


async def lock_route(connection: AsyncConnection, owner: UUID | None, route_id: UUID) -> bool:
    """Return False if this owner has no such route. owner: a team, or None for the routes that all teams share."""
    rows = await connection.execute(text(LOCK_ROUTE), {"owner": owner, "route_id": route_id})
    return rows.scalar_one_or_none() is not None


async def is_name_taken(connection: AsyncConnection, owner: UUID | None, name: str, except_for: UUID | None) -> bool:
    values = {"owner": owner, "name": name, "except_for": except_for}
    return bool((await connection.execute(text(IS_NAME_TAKEN), values)).scalar_one())


async def is_model(connection: AsyncConnection, name: str) -> bool:
    return bool((await connection.execute(text(IS_MODEL), {"name": name})).scalar_one())


async def add_route(connection: AsyncConnection, owner: UUID | None, name: str, strategy: Strategy) -> UUID:
    values = {"owner": owner, "name": name, "strategy": strategy}
    route_id: UUID = (await connection.execute(text(ADD_ROUTE), values)).scalar_one()
    return route_id


async def change_route(connection: AsyncConnection, route_id: UUID, name: str, strategy: Strategy) -> None:
    await connection.execute(text(CHANGE_ROUTE), {"route_id": route_id, "name": name, "strategy": strategy})


async def remove_route(connection: AsyncConnection, route_id: UUID) -> None:
    await connection.execute(text(REMOVE_ROUTE), {"route_id": route_id})


async def replace_targets(
    connection: AsyncConnection, owner: UUID | None, route_id: UUID, targets: list[tuple[UUID, int]]
) -> None:
    """targets: model and weight, the first choice first."""
    await connection.execute(text(REMOVE_TARGETS), {"route_id": route_id})
    values = {
        "owner": owner,
        "route_id": route_id,
        "models": [model for model, _ in targets],
        "weights": [weight for _, weight in targets],
    }
    await connection.execute(text(ADD_TARGETS), values)


async def count_defaults(connection: AsyncConnection, route_id: UUID) -> int:
    """How many teams have this route as their default."""
    return int((await connection.execute(text(COUNT_DEFAULTS), {"route_id": route_id})).scalar_one())


async def set_default_route(connection: AsyncConnection, team_id: UUID, route_id: UUID | None) -> None:
    await connection.execute(text(SET_DEFAULT_ROUTE), {"team_id": team_id, "route_id": route_id})
