"""Provider accounts of a team: add one, ask a second person to approve it, and look after it from then on.

What is approved stays as it was, and a model that is added later waits for a decision of its own.
"""

import json
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from control_plane.domain.addresses import NetworkAddress, check_found, read_endpoint
from control_plane.domain.change_requests import NewEndpoint
from control_plane.domain.known_providers import KnownProviders, Vendor
from control_plane.domain.problems import Conflict, Invalid, NeedsSecondPerson, NotFound
from control_plane.domain.provider_accounts import DataLevel, NewAccount, NewModel, NewPrice, name_in_company
from control_plane.domain.sealing import seal_credential
from control_plane.repositories import change_requests as requests
from control_plane.repositories import provider_accounts as rows
from control_plane.repositories import teams
from control_plane.repositories.provider_accounts import State
from control_plane.services.visit import Visit

# "POST /search", or "GET /places/" for everything below that path. Migration 0021 has the same rule.
IS_CALL = re.compile(r"(GET|POST|PUT|PATCH|DELETE) /[^ ?#\s]*")

type LookUp = Callable[[str, int], Awaitable[Sequence[NetworkAddress]]]


@dataclass(frozen=True)
class Secrets:
    """None: as before, so a new account has none. Empty: remove what we have."""

    credential: str | None
    headers: Mapping[str, str] | None


class ProviderAccounts:
    def __init__(self, sealing_key: bytes, look_up: LookUp, known: KnownProviders, *, allows_private: bool) -> None:
        """look_up: finds the addresses of a name. allows_private: only for development."""
        self.known = known
        self._sealing_key = sealing_key
        self._look_up = look_up
        self._allows_private = allows_private

    async def add(
        self, visit: Visit, name: str, wish: NewAccount, secrets: Secrets, known_models: Sequence[str]
    ) -> UUID:
        """known_models: names from the list of known models. Models of one's own follow with add_model."""
        team = await teams.read_team(visit.connection, visit.team_id)
        name = name_in_company(team.slug, name, is_platform=team.is_platform)
        if await rows.is_name_taken(visit.connection, name):
            raise Conflict(f'"{name}" is the name of another account or of a team already.')
        vendor = self._find_vendor(wish.vendor)
        wish = await self._check_address(wish)
        headers = dict(secrets.headers or {})
        account_id = await rows.add(
            visit.connection,
            visit.team_id,
            name,
            wish.model_copy(update={"header_names": sorted(headers)}),
            visit.person.id,
            credential=self._seal(secrets.credential, wish.base_url),
            headers=self._seal_headers(headers, wish.base_url),
        )
        after = {"name": name, **wish.model_dump(), "header_names": sorted(headers)}
        after["has_credential"] = bool(secrets.credential)
        await visit.record("provider.prepared", "providers", account_id, after=after)
        for model in known_models:
            await self.add_known_model(visit, account_id, model, vendor)
        return account_id

    async def change(self, visit: Visit, account_id: UUID, wish: NewAccount, secrets: Secrets) -> None:
        """Until it is approved."""
        old = await find_to_change(visit, account_id)
        if old.has_models and "web_service" in {old.format, wish.format} and old.format != wish.format:
            raise Invalid("What is in it fits only to the format it has now. Please add a new account.")
        wish = await self._check_address(wish)
        keeps_key = secrets.credential is None and old.has_credential
        keeps_headers = secrets.headers is None and bool(old.header_names)
        if wish.base_url != old.base_url and (keeps_key or keeps_headers):
            raise Invalid("The address is another one now. Please enter its key and headers again.")
        await rows.change(visit.connection, account_id, wish, visit.person.id)
        await self._store(visit, account_id, secrets, wish.base_url)
        before = {"name": old.name, "base_url": old.base_url, "data_level": old.data_level}
        after = {"name": old.name, **wish.model_dump(exclude={"header_names"}), **describe(secrets)}
        await visit.record("provider.changed", "providers", account_id, before=before, after=after)

    async def replace_secrets(self, visit: Visit, account_id: UUID, secrets: Secrets) -> None:
        """Also after the approval, because keys run out. The address stays the same."""
        old = await find(visit, account_id)
        await self._store(visit, account_id, secrets, old.base_url)
        after = {"name": old.name, **describe(secrets)}
        await visit.record("provider.credential_replaced", "providers", account_id, after=after)

    async def add_known_model(self, visit: Visit, account_id: UUID, name: str, vendor: Vendor | None) -> UUID:
        model = next((one for one in vendor.models if one.name == name), None) if vendor else None
        if model is None:
            raise Invalid(f'We do not know a model "{name}" of this provider. You can describe it yourself.')
        return await add_model(visit, account_id, self.known.describe(model))

    async def add_known_models(self, visit: Visit, account_id: UUID, names: Sequence[str]) -> None:
        await find(visit, account_id)
        vendor = self._find_vendor((await rows.read_new_account(visit.connection, account_id)).vendor)
        for name in names:
            await self.add_known_model(visit, account_id, name, vendor)

    def _find_vendor(self, vendor_id: str | None) -> Vendor | None:
        vendor = self.known.find(vendor_id) if vendor_id else None
        if vendor_id and vendor is None:
            raise Invalid("We do not know this provider.")
        return vendor

    async def _check_address(self, wish: NewAccount) -> NewAccount:
        """Return the wish with its address in the form that the gateway expects."""
        endpoint = read_endpoint(wish.base_url, allows_private=self._allows_private)
        found = await self._look_up(endpoint.host, endpoint.port)
        check_found(found, allows_private=self._allows_private)
        return wish.model_copy(update={"base_url": endpoint.address})

    async def _store(self, visit: Visit, account_id: UUID, secrets: Secrets, address: str) -> None:
        if secrets.credential is not None:
            await rows.set_credential(visit.connection, account_id, self._seal(secrets.credential, address))
        if secrets.headers is not None:
            sealed = self._seal_headers(secrets.headers, address)
            await rows.set_headers(visit.connection, account_id, sorted(secrets.headers), sealed)

    def _seal(self, credential: str | None, address: str) -> str | None:
        return seal_credential(self._sealing_key, credential, address) if credential else None

    def _seal_headers(self, headers: Mapping[str, str], address: str) -> str | None:
        return self._seal(json.dumps(headers) if headers else None, address)


async def add_model(visit: Visit, account_id: UUID, wish: NewModel) -> UUID:
    """Also to an account that is approved. The model still waits for a second person."""
    account = await find(visit, account_id)
    if account.is_waiting:
        raise Conflict("Somebody is asked to approve this account as it is. Withdraw that request first.")
    check_kind(account, wish)
    wish = wish.model_copy(update={"name": f"{account.name}/{wish.name}"})
    model_id = await rows.add_model(visit.connection, account_id, wish, visit.person.id)
    if model_id is None:
        raise Conflict(f'There is a model "{wish.name}" already.')
    await visit.record("model.prepared", "models", model_id, after=wish.model_dump())
    return model_id


def check_kind(account: State, wish: NewModel) -> None:
    """A web service has calls, and every other account has models."""
    if account.format == "web_service":
        if wish.kind != "service":
            raise Invalid("This account is a web service, so it has calls and no models.")
        if not IS_CALL.fullmatch(wish.upstream_name):
            raise Invalid("Please write the call as a method and a path, like POST /search or GET /places/.")
    elif wish.kind == "service":
        raise Invalid("Only an account at a web service has calls. This one has models.")
    elif wish.call_micro_inr:
        raise Invalid("A model costs by its tokens, and not by the call.")


async def change_model(visit: Visit, account_id: UUID, model_id: UUID, wish: NewModel) -> None:
    """Until it is approved. Its name stays."""
    account, old = await find_model(visit, account_id, model_id)
    if old.is_approved:
        raise Conflict("It is approved as it is, so it cannot become something else. Please add a new one.")
    if account.is_waiting:
        raise Conflict("Somebody is asked to approve it as it is. Withdraw that request first.")
    check_kind(account, wish)
    before = next(one for one in await rows.read_waiting_models(visit.connection, account_id) if one.name == old.name)
    wish = wish.model_copy(update={"name": old.name})
    await rows.change_model(visit.connection, model_id, wish, visit.person.id)
    await visit.record("model.changed", "models", model_id, before=before.model_dump(), after=wish.model_dump())


async def switch(visit: Visit, account_id: UUID, *, enabled: bool) -> None:
    """With an account, all its models are on or off. Gateways know it within a second."""
    old = await find(visit, account_id)
    await rows.switch(visit.connection, account_id, enabled=enabled)
    before, after = ({"name": old.name, "enabled": value} for value in (old.enabled, enabled))
    await visit.record("provider.changed", "providers", account_id, before=before, after=after)


async def switch_model(visit: Visit, account_id: UUID, model_id: UUID, *, enabled: bool, quality: float | None) -> None:
    """quality: between 0 and 1, for routes that choose the best. None: nobody has judged it yet."""
    _, old = await find_model(visit, account_id, model_id)
    await rows.switch_model(visit.connection, model_id, enabled=enabled, quality=quality)
    before = {"name": old.name, "enabled": old.enabled, "quality": old.quality}
    after = {"name": old.name, "enabled": enabled, "quality": quality}
    await visit.record("model.changed", "models", model_id, before=before, after=after)


async def ask_for_approval(visit: Visit, account_id: UUID, note: str) -> UUID:
    """The request holds everything as it is now. Nobody can change it while somebody decides."""
    account = await find(visit, account_id)
    models = await rows.read_waiting_models(visit.connection, account_id)
    if not models:
        raise Conflict("Everything here is approved already." if account.is_approved else "Please add a model first.")
    wish = await rows.read_new_account(visit.connection, account_id)
    proposal = NewEndpoint(account_id=account_id, name=account.name, models=models, **wish.model_dump())
    request_id = await requests.add_request(visit.connection, visit.team_id, visit.person.id, proposal, note)
    if request_id is None:
        raise Conflict("Somebody asked for this already, and nobody has decided yet.")
    after = {**proposal.model_dump(mode="json"), "note": note}
    await visit.record("request.created", "change_requests", request_id, after=after)
    return request_id


# What only the Platform team does, for the accounts of all teams.


async def approve_or_refuse(visit: Visit, account_id: UUID, team_id: UUID, *, is_approved: bool) -> None:
    """What a decision does. team_id: who asked. Refused: nobody can use it until somebody changes it."""
    await find(visit, account_id, team_id)
    if await rows.has_prepared(visit.connection, account_id, visit.person.id):
        raise NeedsSecondPerson("You prepared this yourself, so somebody else has to decide.")
    if is_approved:
        await rows.approve(visit.connection, account_id, visit.person.id)
    else:
        await rows.refuse(visit.connection, account_id)


async def take_back_approval(visit: Visit, account_id: UUID, team_id: UUID) -> None:
    """From now on nobody can use it, until a second person has approved it again."""
    old = await find(visit, account_id, team_id)
    if not old.is_custom:
        raise Conflict("This one came with the installation and was never approved. You can switch it off.")
    if not old.is_approved:
        raise Conflict("It is not approved.")
    await rows.take_back_approval(visit.connection, account_id)
    action, after = "provider.approval_taken_back", {"name": old.name, "is_approved": False}
    await visit.record(action, "providers", account_id, before={"is_approved": True}, after=after, team=team_id)


async def set_data_level(visit: Visit, account_id: UUID, team_id: UUID, data_level: DataLevel) -> None:
    old = await find(visit, account_id, team_id)
    await rows.set_data_level(visit.connection, account_id, data_level)
    before, after = ({"name": old.name, "data_level": level} for level in (old.data_level, data_level))
    await visit.record("provider.changed", "providers", account_id, before=before, after=after, team=team_id)


async def add_price(visit: Visit, model_id: UUID, price: NewPrice) -> None:
    """From now on. The old price stays, so old costs can be explained."""
    model = await rows.lock_model(visit.connection, model_id)
    if model is None:
        raise NotFound("There is no such model.")
    if price.call_micro_inr and model.kind != "service":
        raise Invalid("A model costs by its tokens, and not by the call.")
    await rows.add_price(visit.connection, model_id, price)
    after = {
        **{"model": model.name, "input": price.input_micro_inr_per_mtok, "output": price.output_micro_inr_per_mtok},
        **{"cache_read": price.cache_read_micro_inr_per_mtok, "cache_write": price.cache_write_micro_inr_per_mtok},
        "call": price.call_micro_inr,
        "source_url": price.price_source,
    }
    await visit.record("price.added", "model_prices", model_id, after=after)


async def find(visit: Visit, account_id: UUID, team_id: UUID | None = None) -> State:
    """Nobody else can change it until this visit is over. team_id: whose account. None: that of the visited team."""
    account = await rows.lock(visit.connection, account_id, team_id or visit.team_id)
    if account is None:
        raise NotFound("There is no such account.")
    return account


async def find_to_change(visit: Visit, account_id: UUID) -> State:
    account = await find(visit, account_id)
    if account.is_approved:
        raise Conflict("It is approved as it is, so it cannot become something else. Please add a new one.")
    if account.is_waiting:
        raise Conflict("Somebody is asked to approve it as it is. Withdraw that request first.")
    return account


async def find_model(visit: Visit, account_id: UUID, model_id: UUID) -> tuple[State, rows.ModelState]:
    account = await find(visit, account_id)
    model = await rows.lock_model(visit.connection, model_id)
    if model is None or model.account_id != account_id:
        raise NotFound("There is no such model.")
    return account, model


def describe(secrets: Secrets) -> dict[str, object]:
    """For the audit log, which never contains a key. Only what was changed."""
    changed: dict[str, object] = {}
    if secrets.credential is not None:
        changed["has_credential"] = secrets.credential != ""
    if secrets.headers is not None:
        changed["header_names"] = sorted(secrets.headers)
    return changed
