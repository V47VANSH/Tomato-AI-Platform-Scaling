"""Switch providers and models on and off, and give a model a new price. Gateways know it within a second."""

from uuid import UUID

from control_plane.domain.problems import NotFound
from control_plane.repositories import models as rows
from control_plane.services.visit import Visit


async def switch_provider(visit: Visit, provider_id: UUID, *, enabled: bool) -> None:
    old = await rows.lock_provider(visit.connection, provider_id)
    if old is None:
        raise NotFound("There is no such provider.")
    await rows.switch_provider(visit.connection, provider_id, enabled=enabled)
    before, after = {"enabled": old[0]}, {"enabled": enabled}
    await visit.record("provider.changed", "providers", provider_id, before=before, after=after)


async def change_model(visit: Visit, model_id: UUID, *, enabled: bool, quality: float | None) -> None:
    """quality: between 0 and 1, for routes that choose the best. None: nobody has judged it yet."""
    old = await find_model(visit, model_id)
    await rows.change_model(visit.connection, model_id, enabled=enabled, quality=quality)
    after = {"name": old.name, "enabled": enabled, "quality": quality}
    await visit.record("model.changed", "models", model_id, before=old.model_dump(), after=after)


async def add_price(visit: Visit, model_id: UUID, input_price: int, output_price: int, source_url: str) -> None:
    """In micro-rupees for a million tokens, from now on. The old price stays, so old costs can be explained."""
    old = await find_model(visit, model_id)
    await rows.add_price(visit.connection, model_id, input_price, output_price, source_url)
    after = {"model": old.name, "input": input_price, "output": output_price, "source_url": source_url}
    await visit.record("price.added", "model_prices", model_id, after=after)


async def find_model(visit: Visit, model_id: UUID) -> rows.ModelState:
    model = await rows.lock_model(visit.connection, model_id)
    if model is None:
        raise NotFound("There is no such model.")
    return model
