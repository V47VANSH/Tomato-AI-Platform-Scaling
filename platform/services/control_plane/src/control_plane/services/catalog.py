"""Fill a new installation with its first providers, models, prices and routes."""

import logging
from importlib.resources import files
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.catalog import Catalog, Model, Provider, Route, parse_catalog
from control_plane.domain.known_providers import KnownProviders, parse_known_providers
from control_plane.domain.known_tool_servers import KnownServer, parse_known_servers
from control_plane.repositories import catalog as rows
from control_plane.repositories.audit import Actor, record

logger = logging.getLogger(__name__)

ACTOR = Actor("service", "catalog")


def read_real_catalog() -> Catalog:
    return parse_catalog(read_file("real.toml"))


def read_test_catalog(mock_provider_url: str) -> Catalog:
    return parse_catalog(read_file("test.toml").replace("{MOCK_PROVIDER_URL}", mock_provider_url))


def read_known_providers() -> KnownProviders:
    """What the console offers when somebody adds an account."""
    return parse_known_providers(read_file("known.toml"), read_real_catalog().usd_inr_rate)


def read_known_tool_servers() -> list[KnownServer]:
    return parse_known_servers(read_file("known_tool_servers.toml"))


def read_file(name: str) -> str:
    return files("control_plane.catalog").joinpath(name).read_text(encoding="utf-8")


async def add_missing(connection: AsyncConnection, catalog: Catalog) -> list[str]:
    """Add what does not exist, and return the names. The rest stays as it is, because an admin may have changed it."""
    added = []
    for provider in catalog.providers:
        added += await add_provider(connection, catalog, provider)
    for route in catalog.routes:
        added += await add_route(connection, route)
    return added


async def add_provider(connection: AsyncConnection, catalog: Catalog, provider: Provider) -> list[str]:
    values = {**provider.model_dump(exclude={"models"}), "is_test": catalog.is_test}
    provider_id = await rows.add(connection, rows.ADD_PROVIDER, values)
    added = []
    if provider_id is None:
        provider_id = await rows.find_provider(connection, provider.name)
        if provider_id is None:
            logger.warning("somebody added an account with the name of a provider", extra={"provider": provider.name})
            return []
    else:
        await record(connection, ACTOR, "provider.created", "providers", provider_id, values)
        added.append(provider.name)
    for model in provider.models:
        added += await add_model(connection, catalog, provider_id, model)
    return added


async def add_model(connection: AsyncConnection, catalog: Catalog, provider_id: UUID, model: Model) -> list[str]:
    values = {**model.model_dump(exclude={"price"}), "provider_id": provider_id}
    model_id = await rows.add(connection, rows.ADD_MODEL, values)
    if model_id is None:
        return []
    await record(connection, ACTOR, "model.created", "models", model_id, values)

    price = {
        "model_id": model_id,
        "input": catalog.in_micro_inr(model.price.input_usd),
        "output": catalog.in_micro_inr(model.price.output_usd),
        "usd_inr_rate": catalog.usd_inr_rate,
        "source_url": model.price.source,
    }
    price_id = await rows.add(connection, rows.ADD_PRICE, price)
    assert price_id is not None  # noqa: S101  a new model has no price yet, so nothing can be in the way
    await record(connection, ACTOR, "price.created", "model_prices", price_id, price)
    return [model.name]


async def add_route(connection: AsyncConnection, route: Route) -> list[str]:
    route_id = await rows.add(connection, rows.ADD_ROUTE, {"name": route.name, "strategy": route.strategy})
    if route_id is None:
        return []
    for position, model in enumerate(route.models, start=1):
        await rows.add_target(connection, route_id, position, model)
    await record(connection, ACTOR, "route.created", "routes", route_id, route.model_dump())
    return [f"route {route.name}"]
