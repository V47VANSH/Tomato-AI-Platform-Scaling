"""Custom models: any server that speaks OpenAI's format. The Platform team prepares them."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, HttpUrl, Secret, StringConstraints

from control_plane.api.forms import Created, MicroRupees, Slug
from control_plane.api.person_access import PersonAccess
from control_plane.domain.custom_models import CustomModel
from control_plane.domain.permissions import Permission
from control_plane.services.custom_models import CustomModels
from control_plane.services.visit import Visit

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
# Sent in a header, where only these signs may stand. Empty: the server needs no key.
Credential = Secret[Annotated[str, StringConstraints(max_length=4000, pattern=r"^[!-~]*$")]]


class CustomModelForm(BaseModel):
    name: Slug
    base_url: Text
    upstream_name: Text
    supports_tools: bool
    supports_json_schema: bool
    context_window: Annotated[int, Field(ge=1, le=100_000_000)]
    input_micro_inr_per_mtok: MicroRupees
    output_micro_inr_per_mtok: MicroRupees
    price_source: HttpUrl | None = None  # None: nobody publishes it, because it is our own server
    credential: Credential | None = None  # None: as before, so a new model has none

    def read(self) -> CustomModel:
        source = self.base_url if self.price_source is None else str(self.price_source)
        return CustomModel(
            **self.model_dump(include=CustomModel.model_fields.keys() - {"price_source"}), price_source=source
        )

    def read_credential(self) -> str | None:
        return None if self.credential is None else self.credential.get_secret_value()


class NewCredential(BaseModel):
    credential: Credential


def create_router(access: PersonAccess, models: CustomModels) -> APIRouter:
    router = APIRouter(prefix="/api/platform/custom-models", tags=["custom models"])
    may_prepare = access.on_platform(Permission.PLATFORM_MODELS_PREPARE)

    @router.post("", status_code=201)
    async def prepare_model(visit: Annotated[Visit, may_prepare], form: CustomModelForm) -> Created:
        """Only the Platform team can use it, until a second person has approved it."""
        return Created(id=await models.prepare(visit, form.read(), form.read_credential()))

    @router.put("/{provider_id}", status_code=204)
    async def change_model(visit: Annotated[Visit, may_prepare], provider_id: UUID, form: CustomModelForm) -> None:
        await models.change(visit, provider_id, form.read(), form.read_credential())

    @router.put("/{provider_id}/credential", status_code=204)
    async def replace_credential(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_PROVIDERS_MANAGE)],
        provider_id: UUID,
        form: NewCredential,
    ) -> None:
        await models.replace_credential(visit, provider_id, form.credential.get_secret_value())

    return router
