"""Routes, and the models they choose between."""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.provider_accounts import DataLevel, ModelKind
from control_plane.domain.route_rules import Rules
from control_plane.repositories.access import Viewer

Strategy = Literal["cheapest", "fastest", "best_quality", "weighted", "in_order"]


class Model(BaseModel):
    id: UUID
    name: str  # what callers send
    provider: str  # its account
    kind: ModelKind
    upstream_name: str  # what the provider calls it
    is_custom: bool  # somebody added its account in the console
    is_approved: bool  # False: nobody can use it yet, except the Platform team if it is its own
    data_level: DataLevel  # the most sensitive data that may be sent there
    has_team: bool  # False: only some people of this team have it, or nobody yet. No route of the team can use it
    is_mine: bool  # whoever is asking may use it now
    supports_tools: bool
    supports_json_schema: bool
    context_window: int
    quality: float | None
    is_slow: bool  # a note from an admin. No route looks at it
    input_micro_inr_per_mtok: int
    output_micro_inr_per_mtok: int
    call_micro_inr: int  # for one call of a web service. 0 for a model
    price_source: str
    price_since: datetime


@dataclass(frozen=True)
class NewTarget:
    model_id: UUID
    weight: int  # only "weighted" looks at it
    rules: Rules


@dataclass(frozen=True)
class NewShadow:
    """One more model, which gets copies of some requests after they were answered. Nobody waits for it."""

    model_id: UUID
    percent: int  # of the requests


@dataclass(frozen=True)
class NewRoute:
    name: str
    strategy: Strategy
    keeps_model_s: int  # how long a conversation stays with the model that answered it. 0: it does not
    slow_after_ms: int  # a model whose first word lately took longer goes to the end. 0: none does
    is_personal: bool  # its answers depend on who asks, so they are never kept for somebody else
    targets: list[NewTarget]  # the first choice first
    shadow: NewShadow | None = None


class Target(BaseModel):
    model_id: UUID
    model: str
    provider: str
    weight: int
    is_usable: bool  # False: the model or its provider is switched off. The gateway leaves it out
    rules: Rules


class Shadow(BaseModel):
    model_id: UUID
    model: str
    percent: int
    is_usable: bool  # as for a target


class Route(BaseModel):
    id: UUID
    name: str
    kind: ModelKind  # of all its models. A route without models counts as one for chats
    is_shared: bool
    owner: str | None  # the team that gave it to us. None: it is our own, or shared by all
    is_default: bool  # what this team gets when a request names no route
    has_team: bool  # as for a model
    is_mine: bool
    strategy: Strategy
    keeps_model_s: int  # this and the next one as in NewRoute
    slow_after_ms: int
    is_personal: bool
    targets: list[Target]  # empty for a route of another team: they do not show what is behind it
    shadow: Shadow | None  # the same


# DISTINCT ON keeps the first row of each model, and that is its newest price.
# The models of the mock provider are only for test teams.
LIST_MODELS = """
SELECT * FROM (
  SELECT DISTINCT ON (models.id)
    models.id, models.alias AS name, providers.name AS provider, models.kind, models.upstream_name, providers.is_custom,
    providers.is_approved AND models.is_approved AS is_approved, providers.data_level,
    opened.thing_id IS NOT NULL AS has_team, mine.thing_id IS NOT NULL AS is_mine,
    models.supports_tools, models.supports_json_schema, models.context_window, models.quality_score::float AS quality,
    models.is_slow,
    prices.input_micro_inr_per_mtok, prices.output_micro_inr_per_mtok, prices.call_micro_inr,
    prices.source_url AS price_source, prices.effective_from AS price_since
  FROM control.known_things(:team_id) AS known (id)
  JOIN control.models ON models.id = known.id
  JOIN control.providers ON providers.id = models.provider_id
  JOIN control.model_prices AS prices ON prices.model_id = models.id AND prices.effective_from <= now()
  LEFT JOIN control.opened_things(:team_id) AS opened ON opened.thing_id = models.id
  LEFT JOIN control.usable_things(:team_id, :role_id, :person_id) AS mine ON mine.thing_id = models.id
  WHERE models.enabled AND providers.enabled
    AND providers.is_test = (SELECT is_eval FROM control.teams WHERE id = :team_id)
  ORDER BY models.id, prices.effective_from DESC
) AS found
ORDER BY provider, name
"""

ROUTES = """
SELECT routes.id, routes.name, routes.team_id, routes.strategy, routes.keeps_model_s, routes.slow_after_ms,
  routes.is_personal, (
    SELECT jsonb_build_object('model_id', shadows.id, 'model', shadows.alias, 'percent', routes.shadow_percent,
      'is_usable', shadows.enabled AND accounts.enabled)
    FROM control.models AS shadows JOIN control.providers AS accounts ON accounts.id = shadows.provider_id
    WHERE shadows.id = routes.shadow_model_id AND routes.shadow_percent > 0
  ) AS shadow,
  coalesce(min(models.kind), 'chat') AS kind,
  coalesce(jsonb_agg(
    jsonb_build_object(
      'model_id', models.id, 'model', models.alias, 'provider', providers.name, 'weight', targets.weight,
      'is_usable', models.enabled AND providers.enabled, 'rules', coalesce(targets.rules, '{}')
    ) ORDER BY targets.position
  ) FILTER (WHERE models.id IS NOT NULL), '[]') AS targets
FROM control.routes
LEFT JOIN control.route_targets AS targets ON targets.route_id = routes.id
LEFT JOIN control.models ON models.id = targets.model_id
LEFT JOIN control.providers ON providers.id = models.provider_id
"""

# "IS NOT DISTINCT FROM": there may be no default route at all, and then the answer has to be "no" and not "unknown".
LIST_ROUTES = f"""
SELECT found.id, found.team_id IS NULL AS is_shared, found.kind, found.strategy, found.keeps_model_s,
  found.slow_after_ms, found.is_personal, found.targets,
  CASE WHEN found.team_id = :team_id THEN found.shadow END AS shadow,
  CASE WHEN found.team_id = :team_id THEN found.name ELSE things.name_for_others END AS name,
  CASE WHEN found.team_id <> :team_id THEN control.name_of('team', found.team_id) END AS owner,
  opened.thing_id IS NOT NULL AS has_team, mine.thing_id IS NOT NULL AS is_mine,
  found.id IS NOT DISTINCT FROM coalesce(teams.default_route_id, shared.id) AS is_default
FROM ({ROUTES} WHERE routes.id IN (SELECT control.known_things(:team_id)) GROUP BY routes.id) AS found
JOIN control.things ON things.id = found.id
JOIN control.teams ON teams.id = :team_id
LEFT JOIN control.routes AS shared ON shared.team_id IS NULL AND shared.name = 'default'
LEFT JOIN control.opened_things(:team_id) AS opened ON opened.thing_id = found.id
LEFT JOIN control.usable_things(:team_id, :role_id, :person_id) AS mine ON mine.thing_id = found.id
WHERE found.team_id = :team_id OR things.is_test = teams.is_eval OR found.id = teams.default_route_id
ORDER BY found.team_id = :team_id DESC NULLS LAST, name
"""  # noqa: S608  both parts are written in this file

LIST_SHARED_ROUTES = f"""
SELECT found.id, found.name, found.kind, true AS is_shared, NULL AS owner, found.strategy, found.keeps_model_s,
  found.slow_after_ms, found.is_personal, found.targets, found.shadow,
  found.name = 'default' AS is_default, true AS has_team, true AS is_mine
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

ADD_ROUTE = """
INSERT INTO control.routes (
  team_id, name, strategy, keeps_model_s, slow_after_ms, is_personal, shadow_model_id, shadow_percent
) VALUES (
  :owner, :name, :strategy, :keeps_model_s, :slow_after_ms, :is_personal, :shadow_model_id, :shadow_percent
) RETURNING id
"""
CHANGE_ROUTE = """
UPDATE control.routes
SET name = :name, strategy = :strategy, keeps_model_s = :keeps_model_s, slow_after_ms = :slow_after_ms,
  is_personal = :is_personal, shadow_model_id = :shadow_model_id, shadow_percent = :shadow_percent
WHERE id = :route_id
"""
REMOVE_ROUTE = "DELETE FROM control.routes WHERE id = :route_id"
REMOVE_TARGETS = "DELETE FROM control.route_targets WHERE route_id = :route_id"

# The order of the list is the order of the fallback.
ADD_TARGETS = """
INSERT INTO control.route_targets (route_id, team_id, model_id, weight, rules, position)
SELECT :route_id, :owner, wished.*
FROM unnest(cast(:models AS uuid[]), cast(:weights AS smallint[]), cast(:rules AS jsonb[])) WITH ORDINALITY AS wished
"""

COUNT_DEFAULTS = "SELECT count(*) FROM control.teams WHERE default_route_id = :route_id"
SET_DEFAULT_ROUTE = "UPDATE control.teams SET default_route_id = :route_id WHERE id = :team_id"


async def list_models(connection: AsyncConnection, viewer: Viewer) -> list[Model]:
    """The models that this team knows about."""
    return [Model(**row) for row in (await connection.execute(text(LIST_MODELS), vars(viewer))).mappings()]


async def list_routes(connection: AsyncConnection, viewer: Viewer) -> list[Route]:
    return [Route(**row) for row in (await connection.execute(text(LIST_ROUTES), vars(viewer))).mappings()]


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


async def add_route(connection: AsyncConnection, owner: UUID | None, route: NewRoute) -> UUID:
    route_id: UUID = (await connection.execute(text(ADD_ROUTE), {"owner": owner, **values_of(route)})).scalar_one()
    await replace_targets(connection, owner, route_id, route.targets)
    return route_id


async def change_route(connection: AsyncConnection, owner: UUID | None, route_id: UUID, route: NewRoute) -> None:
    await connection.execute(text(CHANGE_ROUTE), {"route_id": route_id, **values_of(route)})
    await replace_targets(connection, owner, route_id, route.targets)


def values_of(route: NewRoute) -> dict[str, object]:
    return {
        "name": route.name,
        "strategy": route.strategy,
        "keeps_model_s": route.keeps_model_s,
        "slow_after_ms": route.slow_after_ms,
        "is_personal": route.is_personal,
        "shadow_model_id": route.shadow and route.shadow.model_id,
        "shadow_percent": route.shadow.percent if route.shadow else 0,
    }


async def remove_route(connection: AsyncConnection, route_id: UUID) -> None:
    await connection.execute(text(REMOVE_ROUTE), {"route_id": route_id})


async def replace_targets(
    connection: AsyncConnection, owner: UUID | None, route_id: UUID, targets: list[NewTarget]
) -> None:
    await connection.execute(text(REMOVE_TARGETS), {"route_id": route_id})
    rules = [target.rules.to_store() for target in targets]
    values = {
        "owner": owner,
        "route_id": route_id,
        "models": [target.model_id for target in targets],
        "weights": [target.weight for target in targets],
        "rules": [None if chosen is None else json.dumps(chosen) for chosen in rules],
    }
    await connection.execute(text(ADD_TARGETS), values)


async def count_defaults(connection: AsyncConnection, route_id: UUID) -> int:
    """How many teams have this route as their default."""
    return int((await connection.execute(text(COUNT_DEFAULTS), {"route_id": route_id})).scalar_one())


async def set_default_route(connection: AsyncConnection, team_id: UUID, route_id: UUID | None) -> None:
    await connection.execute(text(SET_DEFAULT_ROUTE), {"team_id": team_id, "route_id": route_id})
