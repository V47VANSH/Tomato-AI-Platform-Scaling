"""The cache of a team: whether it is on, how careful it is, and how often it had an answer."""

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field

from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.repositories.cache import CachePolicy
from control_plane.services import cache
from control_plane.services.cache import Cache
from control_plane.services.visit import Visit


class CacheForm(BaseModel):
    enabled: bool
    similarity_threshold: Annotated[float, Field(ge=0.80, le=1.00, multiple_of=0.01)]
    ttl_seconds: Annotated[int, Field(ge=60, le=604_800)]


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}/cache", tags=["team"])

    @router.get("")
    async def show_cache(visit: Annotated[Visit, rules.may_look]) -> Cache:
        return await cache.show(visit)

    @router.put("", status_code=204)
    async def change_cache(visit: Annotated[Visit, rules.may(Permission.CACHE_EDIT)], form: CacheForm) -> None:
        await cache.change(visit, CachePolicy(form.enabled, form.similarity_threshold, form.ttl_seconds))

    @router.delete("/entries", status_code=204)
    async def empty_cache(visit: Annotated[Visit, rules.may(Permission.CACHE_EDIT)]) -> None:
        await cache.empty(visit)

    return router
