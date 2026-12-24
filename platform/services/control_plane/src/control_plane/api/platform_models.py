"""Providers, their models and prices, for the Platform team."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, HttpUrl

from control_plane.api.forms import MicroRupees
from control_plane.api.person_access import PersonAccess
from control_plane.domain.permissions import Permission
from control_plane.repositories import models as rows
from control_plane.services import models
from control_plane.services.visit import Visit


class ProviderForm(BaseModel):
    enabled: bool


class ModelForm(BaseModel):
    enabled: bool
    quality: Annotated[float, Field(ge=0, le=1)] | None


class NewPrice(BaseModel):
    input_micro_inr_per_mtok: MicroRupees
    output_micro_inr_per_mtok: MicroRupees
    source_url: HttpUrl  # where the provider says so


def create_router(access: PersonAccess) -> APIRouter:
    router = APIRouter(prefix="/api/platform", tags=["models of all teams"])
    may_manage = access.on_platform(Permission.PLATFORM_PROVIDERS_MANAGE)

    @router.get("/providers")
    async def list_providers(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_SETTINGS_READ)],
    ) -> list[rows.Provider]:
        return await rows.list_providers(visit.connection)

    @router.put("/providers/{provider_id}", status_code=204)
    async def switch_provider(visit: Annotated[Visit, may_manage], provider_id: UUID, form: ProviderForm) -> None:
        await models.switch_provider(visit, provider_id, enabled=form.enabled)

    @router.put("/models/{model_id}", status_code=204)
    async def change_model(visit: Annotated[Visit, may_manage], model_id: UUID, form: ModelForm) -> None:
        await models.change_model(visit, model_id, enabled=form.enabled, quality=form.quality)

    @router.post("/models/{model_id}/prices", status_code=204)
    async def add_price(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_PRICES_MANAGE)], model_id: UUID, form: NewPrice
    ) -> None:
        await models.add_price(
            visit, model_id, form.input_micro_inr_per_mtok, form.output_micro_inr_per_mtok, str(form.source_url)
        )

    return router
