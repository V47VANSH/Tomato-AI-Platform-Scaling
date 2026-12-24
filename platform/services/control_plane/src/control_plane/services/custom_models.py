"""Custom models: prepare one, try it in the Platform team, and ask a second person to open it for all teams."""

from collections.abc import Awaitable, Callable, Sequence
from uuid import UUID

from control_plane.domain.addresses import NetworkAddress, check_found, read_endpoint
from control_plane.domain.change_requests import NewEndpoint
from control_plane.domain.custom_models import RESERVED_NAMES, CustomModel
from control_plane.domain.problems import Conflict, Invalid, NeedsSecondPerson, NotFound
from control_plane.domain.sealing import seal_credential
from control_plane.repositories import change_requests as requests
from control_plane.repositories import custom_models as rows
from control_plane.repositories.custom_models import Preparation
from control_plane.services.visit import Visit

type LookUp = Callable[[str, int], Awaitable[Sequence[NetworkAddress]]]

PRICE = {"input_micro_inr_per_mtok", "output_micro_inr_per_mtok", "price_source"}  # the fields that make a price


class CustomModels:
    def __init__(self, sealing_key: bytes, look_up: LookUp, *, allows_private: bool) -> None:
        """look_up: finds the addresses of a name. allows_private: only for development."""
        self._sealing_key = sealing_key
        self._look_up = look_up
        self._allows_private = allows_private

    async def prepare(self, visit: Visit, wish: CustomModel, credential: str | None) -> UUID:
        """From now on the Platform team can try it. credential: the key of the server, if it needs one."""
        wish = await self._check(visit, wish, except_for=None)
        provider_id = await rows.add(visit.connection, wish, self._seal(credential, wish.base_url), visit.person.id)
        after = describe(wish, has_credential=bool(credential))
        await visit.record("provider.prepared", "providers", provider_id, after=after)
        return provider_id

    async def change(self, visit: Visit, provider_id: UUID, wish: CustomModel, credential: str | None) -> None:
        """Until it is approved. credential: None keeps the one we have, and an empty one removes it."""
        old = await find(visit, provider_id)
        if old.is_approved:
            raise Conflict("It is approved as it is, so it cannot become something else. Please prepare a new one.")
        if old.is_waiting:
            raise Conflict("Somebody is asked to approve it as it is. Withdraw that request first.")
        wish = await self._check(visit, wish, except_for=provider_id)
        if credential is None and old.has_credential and wish.base_url != old.model.base_url:
            raise Invalid("The address is another one now. Please enter the key for it again.")
        await rows.change(visit.connection, provider_id, wish, visit.person.id)
        if credential is not None:
            await rows.set_credential(visit.connection, provider_id, self._seal(credential, wish.base_url))
        if wish.model_dump(include=PRICE) != old.model.model_dump(include=PRICE):
            await rows.add_price(visit.connection, provider_id, wish)
        before = describe(old.model, has_credential=old.has_credential)
        after = describe(wish, has_credential=old.has_credential if credential is None else credential != "")
        await visit.record("provider.changed", "providers", provider_id, before=before, after=after)

    async def replace_credential(self, visit: Visit, provider_id: UUID, credential: str) -> None:
        """Also after the approval, because keys run out. The address stays the same."""
        old = await find(visit, provider_id)
        await rows.set_credential(visit.connection, provider_id, self._seal(credential, old.model.base_url))
        after = {"name": old.model.name, "has_credential": credential != ""}
        await visit.record("provider.credential_replaced", "providers", provider_id, after=after)

    async def _check(self, visit: Visit, wish: CustomModel, except_for: UUID | None) -> CustomModel:
        """Return the wish with its address in the form that the gateway expects."""
        if wish.name in RESERVED_NAMES or await rows.is_name_taken(visit.connection, wish.name, except_for):
            raise Conflict(f'"{wish.name}" is the name of another model, provider or route already.')
        endpoint = read_endpoint(wish.base_url, allows_private=self._allows_private)
        found = await self._look_up(endpoint.host, endpoint.port)
        check_found(found, allows_private=self._allows_private)
        return wish.model_copy(update={"base_url": endpoint.address})

    def _seal(self, credential: str | None, address: str) -> str | None:
        return seal_credential(self._sealing_key, credential, address) if credential else None


async def ask_for_approval(visit: Visit, provider_id: UUID, note: str) -> UUID:
    """The request holds everything as it is now. Nobody can change it while somebody decides."""
    preparation = await find(visit, provider_id)
    if preparation.is_approved:
        raise Conflict("It is approved already.")
    wish = NewEndpoint(provider_id=provider_id, **preparation.model.model_dump())
    request_id = await requests.add_request(visit.connection, visit.team_id, visit.person.id, wish, note)
    if request_id is None:
        raise Conflict("Somebody asked for this already, and nobody has decided yet.")
    after = {**wish.model_dump(mode="json"), "note": note}
    await visit.record("request.created", "change_requests", request_id, after=after)
    return request_id


async def open_or_close(visit: Visit, provider_id: UUID, *, is_approved: bool) -> None:
    """What a decision does. Refused: not even the Platform team can use it, until somebody changes it."""
    preparation = await find(visit, provider_id)
    if preparation.prepared_by == visit.person.id:
        raise NeedsSecondPerson("You prepared this yourself, so somebody else has to decide.")
    if is_approved:
        await rows.approve(visit.connection, provider_id, visit.person.id)
    else:
        await rows.switch_off(visit.connection, provider_id)


async def find(visit: Visit, provider_id: UUID) -> Preparation:
    """Nobody else can change it until this visit is over."""
    preparation = await rows.lock(visit.connection, provider_id)
    if preparation is None:
        raise NotFound("There is no such custom model.")
    return preparation


def describe(model: CustomModel, *, has_credential: bool) -> dict[str, object]:
    """For the audit log, which never contains a key."""
    return {**model.model_dump(), "has_credential": has_credential}
