"""Routes. owner: the team that a route belongs to, or None for a route that all teams share."""

from uuid import UUID

from control_plane.domain.problems import Conflict, Invalid, NotFound
from control_plane.repositories import routes as rows
from control_plane.repositories.routes import Model, NewRoute, NewTarget, Route, Target
from control_plane.services.access import look_as
from control_plane.services.visit import Visit

# The route of every team that has chosen none (repositories/snapshot.py). Without it those teams could ask nothing.
FALLBACK = "default"


async def create_route(visit: Visit, owner: UUID | None, wish: NewRoute) -> UUID:
    models = await check_wish(visit, owner, wish)
    route_id = await rows.add_route(visit.connection, owner, wish)
    await visit.record("route.created", "routes", route_id, after=describe_wish(wish, models))
    return route_id


async def change_route(visit: Visit, owner: UUID | None, route_id: UUID, wish: NewRoute) -> None:
    old = await find_route(visit, owner, route_id)
    if owner is None and old.name == FALLBACK and wish.name != FALLBACK:
        raise Conflict(f'Teams without a virtual model of their own use "{FALLBACK}", so its name must stay.')
    models = await check_wish(visit, owner, wish, except_for=route_id)
    await rows.change_route(visit.connection, owner, route_id, wish)
    after = describe_wish(wish, models)
    await visit.record("route.changed", "routes", route_id, before=describe(old), after=after)


async def remove_route(visit: Visit, owner: UUID | None, route_id: UUID) -> None:
    route = await find_route(visit, owner, route_id)
    if owner is None and route.name == FALLBACK:
        raise Conflict(f'Teams without a virtual model of their own use "{FALLBACK}", so it must stay.')
    if teams := await rows.count_defaults(visit.connection, route_id):
        whose = "your team" if owner is not None else f"{teams} teams"
        raise Conflict(f"This is the default virtual model of {whose}. Choose another one first.")
    await rows.remove_route(visit.connection, route_id)
    await visit.record("route.removed", "routes", route_id, before=describe(route))


async def choose_default(visit: Visit, route_id: UUID | None) -> None:
    """None: go back to the one that all teams share."""
    routes = await rows.list_routes(visit.connection, look_as(visit))
    old = next((route.name for route in routes if route.is_default), None)
    chosen = next((route for route in routes if route.id == route_id and route.has_team), None)
    if route_id is not None and chosen is None:
        raise NotFound("Your team has no such virtual model.")
    if chosen is not None and chosen.kind != "chat":
        raise Invalid("The default virtual model must be one for chats.")
    new = None if chosen is None else chosen.name
    await rows.set_default_route(visit.connection, visit.team_id, route_id)
    before, after = {"default_route": old}, {"default_route": new}
    await visit.record("route.default_chosen", "teams", visit.team_id, before=before, after=after)


async def find_route(visit: Visit, owner: UUID | None, route_id: UUID) -> Route:
    if await rows.lock_route(visit.connection, owner, route_id):
        if owner is None:
            routes = await rows.list_shared_routes(visit.connection)
        else:
            routes = await rows.list_routes(visit.connection, look_as(visit))
        return next(route for route in routes if route.id == route_id)
    raise NotFound("There is no such virtual model here.")


async def check_wish(
    visit: Visit, owner: UUID | None, wish: NewRoute, except_for: UUID | None = None
) -> dict[UUID, Model]:
    """Return all models that this owner can put into a route."""
    if await rows.is_name_taken(visit.connection, owner, wish.name, except_for):
        raise Conflict(f'There is a virtual model with the name "{wish.name}" already.')
    if await rows.is_model(visit.connection, wish.name):
        raise Conflict(f'"{wish.name}" is the name of a model. Callers could not say which of the two they mean.')
    # What nobody has approved yet must not reach all teams through a route that they share.
    models = {
        model.id: model
        for model in await rows.list_models(visit.connection, look_as(visit))
        if model.has_team and (model.is_approved or owner is not None)
    }
    chosen = [target.model_id for target in wish.targets]
    if len(set(chosen)) < len(chosen):
        raise Invalid("Each model can be in a virtual model only once.")
    if not set(chosen) <= set(models):
        raise Invalid("One of these models does not exist, is switched off, or is not for your whole team.")
    check_kinds([models[model] for model in chosen], is_default=owner is None and wish.name == FALLBACK)
    if wish.strategy == "weighted" and not any(target.weight for target in wish.targets):
        raise Invalid("At least one model needs a weight above 0.")
    check_shadow(wish, owner, models)
    return models


def check_shadow(wish: NewRoute, owner: UUID | None, models: dict[UUID, Model]) -> None:
    if wish.shadow is None:
        return
    if owner is None:
        raise Invalid("Copies cost the team that asks. So only a virtual model of one team can have them.")
    model = models.get(wish.shadow.model_id)
    if model is None:
        raise Invalid("The model for copies does not exist, is switched off, or is not for your whole team.")
    if model.kind != "chat" or any(models[target.model_id].kind != "chat" for target in wish.targets):
        raise Invalid("Only requests of chats can be copied.")
    if model.id in {target.model_id for target in wish.targets}:
        raise Invalid("The model for copies answers in this virtual model already. Give both a weight to compare them.")


def check_kinds(models: list[Model], *, is_default: bool) -> None:
    """Whatever model of a route answers, the caller must be able to use the answer."""
    kinds = {model.kind for model in models}
    if "service" in kinds:
        # A call can have an effect, so nobody may send it to a second service because the first one failed.
        raise Invalid("Calls of a web service cannot be in a virtual model.")
    if len(kinds) > 1:
        raise Invalid("All models of a virtual model must be of the same kind.")
    if is_default and kinds != {"chat"}:
        raise Invalid(f'"{FALLBACK}" must have models for chats, because it answers everybody who names no model.')
    # Numbers that two different models have made of the same text cannot be compared. Some providers write the maker in
    # front of a model's name and some do not: "BAAI/bge-m3" and "bge-m3".
    if kinds == {"embedding"} and len({model.upstream_name.rsplit("/")[-1].lower() for model in models}) > 1:
        raise Invalid("All models of a virtual model for embeddings must be the same model, at different providers.")


def describe_wish(wish: NewRoute, models: dict[UUID, Model]) -> dict[str, object]:
    targets = [describe_target(models[target.model_id].name, target) for target in wish.targets]
    copies = describe_copies(models[wish.shadow.model_id].name, wish.shadow.percent) if wish.shadow else None
    return describe_whole(wish, targets, copies)


def describe(route: Route) -> dict[str, object]:
    targets = [describe_target(target.model, target) for target in route.targets]
    return describe_whole(
        route, targets, describe_copies(route.shadow.model, route.shadow.percent) if route.shadow else None
    )


def describe_copies(model: str, percent: int) -> dict[str, object]:
    return {"model": model, "percent": percent}


def describe_whole(
    route: NewRoute | Route, targets: list[dict[str, object]], copies: dict[str, object] | None
) -> dict[str, object]:
    """What the audit log says about a route. What is as usual is left out."""
    described: dict[str, object] = {"name": route.name, "strategy": route.strategy, "targets": targets}
    if route.keeps_model_s:
        described["keeps_model_s"] = route.keeps_model_s
    if route.slow_after_ms:
        described["slow_after_ms"] = route.slow_after_ms
    if route.is_personal:
        described["is_personal"] = True
    if copies:
        described["copies"] = copies
    return described


def describe_target(model: str, target: NewTarget | Target) -> dict[str, object]:
    rules = target.rules.to_store()
    return {"model": model, "weight": target.weight, **({"rules": rules} if rules else {})}
