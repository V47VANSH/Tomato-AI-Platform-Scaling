"""Accounts at providers. Any team can add one, for a provider that we know or for a server of its own. A second person,
of the Platform team, approves it."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, HttpUrl, Secret, StringConstraints

from control_plane.api.forms import Created, Price, Slug, Words
from control_plane.api.person_access import PersonAccess
from control_plane.api.team_access import TeamRules
from control_plane.domain.known_providers import KnownProviders
from control_plane.domain.permissions import Permission
from control_plane.domain.provider_accounts import DataLevel, Format, ModelKind, NewModel, NewPrice
from control_plane.domain.provider_accounts import NewAccount as AccountWish
from control_plane.repositories import provider_accounts as rows
from control_plane.repositories.provider_accounts import ProviderAccount
from control_plane.services import provider_accounts as accounts
from control_plane.services.outside import Secrets
from control_plane.services.provider_accounts import ProviderAccounts
from control_plane.services.visit import Visit

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
# Sent in a header, where only these signs may stand. Empty: the server needs no key.
Credential = Secret[Annotated[str, StringConstraints(max_length=4000, pattern=r"^[!-~]*$")]]
HeaderName = Annotated[str, StringConstraints(max_length=100, pattern=r"^[A-Za-z0-9-]+$")]
HeaderValue = Secret[Annotated[str, StringConstraints(min_length=1, max_length=4000, pattern=r"^[ -~]*$")]]
# "gpt-6-luna" or "llama-3.3:70b". The name of the account is put in front of it.
ModelName = Annotated[str, StringConstraints(max_length=80, pattern=r"^[a-z0-9]([a-z0-9._:-]*[a-z0-9])?$")]


class SecretsForm(BaseModel):
    """None: as before, so a new account has none."""

    credential: Credential | None = None
    headers: Annotated[dict[HeaderName, HeaderValue], Field(max_length=10)] | None = None  # besides the key

    def read_secrets(self) -> Secrets:
        return Secrets(
            None if self.credential is None else self.credential.get_secret_value(),
            None if self.headers is None else {name: value.get_secret_value() for name, value in self.headers.items()},
        )


class AccountForm(SecretsForm):
    format: Format = "openai_format"
    base_url: Text
    data_level: DataLevel = "internal"

    def read(self, vendor: str | None = None) -> AccountWish:
        fields = self.model_dump(include={"format", "base_url", "data_level"})
        return AccountWish(vendor=vendor, header_names=[], **fields)


class NewAccountForm(AccountForm):
    name: Slug  # for a team, its own name is put in front
    vendor: Text | None = None  # one of GET /api/known-providers. None: a server that we do not know
    known_models: Annotated[list[Text], Field(max_length=100)] = []  # of that provider, with the prices of the list


class PriceForm(BaseModel):
    input_micro_inr_per_mtok: Price
    output_micro_inr_per_mtok: Price
    cache_read_micro_inr_per_mtok: Price | None = None  # None: the same as the rest of the input
    cache_write_micro_inr_per_mtok: Price | None = None
    call_micro_inr: Price = 0  # for one call of a web service


class ModelForm(PriceForm):
    """A model that somebody describes by hand."""

    kind: ModelKind = "chat"
    upstream_name: Text
    supports_tools: bool = False
    supports_json_schema: bool = False
    context_window: Annotated[int, Field(ge=1, le=10_000_000)]
    price_source: HttpUrl | None = None  # None: nobody publishes it, because it is our own server

    def read(self, name: str = "") -> NewModel:
        source = "typed in by hand" if self.price_source is None else str(self.price_source)
        return NewModel(name=name, price_source=source, **self.model_dump(exclude={"price_source", "name"}))


class NewModelForm(ModelForm):
    name: ModelName


class KnownModels(BaseModel):
    names: Annotated[list[Text], Field(min_length=1, max_length=100)]


class Switch(BaseModel):
    enabled: bool


class ModelSwitch(Switch):
    quality: Annotated[float, Field(ge=0, le=1)] | None = None
    is_slow: bool = False


class Note(BaseModel):
    note: Words


class NewDataLevel(BaseModel):
    data_level: DataLevel


class NewPriceForm(PriceForm):
    source_url: HttpUrl  # where the provider says so


def create_router(rules: TeamRules, access: PersonAccess, service: ProviderAccounts) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["provider accounts"])
    may_prepare = rules.may(Permission.ACCOUNTS_PREPARE)
    may_manage = rules.may(Permission.ACCOUNTS_MANAGE)
    one = "/teams/{team_id}/provider-accounts/{account_id}"

    @router.get("/teams/{team_id}/known-providers")
    async def list_known_providers(_: Annotated[Visit, rules.may_look]) -> KnownProviders:
        """With their addresses, models and prices, so that nobody has to look them up."""
        return service.known

    @router.get("/teams/{team_id}/provider-accounts")
    async def list_accounts(visit: Annotated[Visit, rules.may_look]) -> list[ProviderAccount]:
        """Those of this team. What it may use of others is in GET /api/teams/{team_id}/access."""
        return await rows.list_of_team(visit.connection, visit.team_id)

    @router.post("/teams/{team_id}/provider-accounts", status_code=201)
    async def add_account(visit: Annotated[Visit, may_prepare], form: NewAccountForm) -> Created:
        """Nobody can use it before a second person has approved it. Only the Platform team can try its own."""
        account_id = await service.add(visit, form.name, form.read(form.vendor), form.read_secrets(), form.known_models)
        return Created(id=account_id)

    @router.put(one, status_code=204)
    async def change_account(visit: Annotated[Visit, may_prepare], account_id: UUID, form: AccountForm) -> None:
        """Until it is approved."""
        await service.change(visit, account_id, form.read(), form.read_secrets())

    @router.put(f"{one}/secrets", status_code=204)
    async def replace_secrets(visit: Annotated[Visit, may_manage], account_id: UUID, form: SecretsForm) -> None:
        """Its key and its headers, also after the approval."""
        await service.replace_secrets(visit, account_id, form.read_secrets())

    @router.put(f"{one}/switch", status_code=204)
    async def switch_account(visit: Annotated[Visit, may_manage], account_id: UUID, form: Switch) -> None:
        """With all its models."""
        await accounts.switch(visit, account_id, enabled=form.enabled)

    @router.post(f"{one}/approval", status_code=201)
    async def ask_for_approval(visit: Annotated[Visit, may_prepare], account_id: UUID, form: Note) -> Created:
        """For the account and all its models that are not approved yet."""
        return Created(id=await accounts.ask_for_approval(visit, account_id, form.note))

    @router.post(f"{one}/models", status_code=201)
    async def add_model(visit: Annotated[Visit, may_prepare], account_id: UUID, form: NewModelForm) -> Created:
        return Created(id=await accounts.add_model(visit, account_id, form.read(form.name)))

    @router.post(f"{one}/known-models", status_code=204)
    async def add_known_models(visit: Annotated[Visit, may_prepare], account_id: UUID, form: KnownModels) -> None:
        """From the list of known models, with the prices in it."""
        await service.add_known_models(visit, account_id, form.names)

    @router.put(f"{one}/models/{{model_id}}", status_code=204)
    async def change_model(
        visit: Annotated[Visit, may_prepare], account_id: UUID, model_id: UUID, form: ModelForm
    ) -> None:
        """Until it is approved."""
        await accounts.change_model(visit, account_id, model_id, form.read())

    @router.put(f"{one}/models/{{model_id}}/switch", status_code=204)
    async def switch_model(
        visit: Annotated[Visit, may_manage], account_id: UUID, model_id: UUID, form: ModelSwitch
    ) -> None:
        await accounts.switch_model(
            visit, account_id, model_id, enabled=form.enabled, quality=form.quality, is_slow=form.is_slow
        )

    # The Platform team, for the accounts of all teams.

    may_run = access.on_platform(Permission.PLATFORM_PROVIDERS_MANAGE)
    of_team = "/platform/teams/{team_id}/provider-accounts/{account_id}"

    @router.get("/platform/provider-accounts")
    async def list_all_accounts(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_SETTINGS_READ)],
    ) -> list[ProviderAccount]:
        return await rows.list_of_all_teams(visit.connection)

    @router.put(f"{of_team}/data-level", status_code=204)
    async def set_data_level(
        visit: Annotated[Visit, may_run], team_id: UUID, account_id: UUID, form: NewDataLevel
    ) -> None:
        """The most sensitive data that may be sent there. After the approval no team can raise it itself."""
        await accounts.set_data_level(visit, account_id, team_id, form.data_level)

    @router.delete(f"{of_team}/approval", status_code=204)
    async def take_back_approval(visit: Annotated[Visit, may_run], team_id: UUID, account_id: UUID) -> None:
        """From now on nobody can use it, until a second person has approved it again."""
        await accounts.take_back_approval(visit, account_id, team_id)

    @router.post("/platform/models/{model_id}/prices", status_code=204)
    async def add_price(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_PRICES_MANAGE)],
        model_id: UUID,
        form: NewPriceForm,
    ) -> None:
        price = NewPrice(price_source=str(form.source_url), **form.model_dump(exclude={"source_url"}))
        await accounts.add_price(visit, model_id, price)

    return router
