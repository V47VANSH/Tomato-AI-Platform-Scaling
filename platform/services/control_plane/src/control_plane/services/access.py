"""Give access to a thing, take it back, and ask for it (docs/decisions/0041-one-way-to-give-access-v2.md)."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from control_plane.domain.change_requests import MoreAccess
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Conflict, Invalid, NotAllowed, NotFound
from control_plane.domain.things import NAMES, May, Receiver
from control_plane.repositories import access as rows
from control_plane.repositories import change_requests as requests
from control_plane.repositories.access import Thing, Viewer
from control_plane.services.visit import Visit


@dataclass(frozen=True)
class GrantWish:
    may: May
    to_kind: Receiver
    to_team_id: UUID | None  # None: our own team, or everyone
    to_id: UUID | None  # of a role, person or application
    ends_at: datetime | None


def look_as(visit: Visit) -> Viewer:
    return Viewer(visit.team_id, visit.person.id, visit.access.role_id)


async def find_thing(visit: Visit, thing_id: UUID) -> Thing:
    thing = await rows.read_thing(visit.connection, look_as(visit), thing_id)
    if thing is None:
        raise NotFound("There is no such thing here.")
    return thing


async def find_to_manage(visit: Visit, thing_id: UUID) -> Thing:
    """Whoever decides about access in this team can manage everything it has. Others only what was given to them so."""
    thing = await find_thing(visit, thing_id)
    if not thing.may_manage:
        visit.access.check(Permission.ACCESS_MANAGE)
    return thing


async def give(visit: Visit, thing_id: UUID, wish: GrantWish) -> UUID:
    """Given already: then only its end changes."""
    thing = await find_to_manage(visit, thing_id)
    to_team = None if wish.to_kind == "everyone" else wish.to_team_id or visit.team_id
    if to_team != visit.team_id:
        check_may_share(visit, thing, wish)
    elif wish.to_kind == "team":
        raise Invalid("Your team has it already. You can keep it for some of you, and then choose who gets it.")
    if (wish.to_kind in ("role", "person", "application")) != (wish.to_id is not None):
        raise Invalid("Please say who gets it.")
    if wish.ends_at is not None and wish.ends_at <= datetime.now(UTC):
        raise Invalid("This end is in the past.")
    name = await rows.find_receiver(visit.connection, wish.to_kind, to_team, wish.to_id)
    if name is None:
        raise NotFound(f"There is no such {wish.to_kind} in that team.")
    return await write_grant(visit, thing, wish, to_team, name)


async def write_grant(visit: Visit, thing: Thing, wish: GrantWish, to_team: UUID | None, name: str) -> UUID:
    values = {
        "thing_id": thing.id,
        "given_in": visit.team_id,
        "may": wish.may,
        "to_kind": wish.to_kind,
        "to_team_id": to_team,
        "to_id": wish.to_id,
        "given_by": visit.person.id,
        "ends_at": wish.ends_at,
    }
    grant_id = await rows.give(visit.connection, values)
    after = {
        "thing": describe(thing),
        "may": wish.may,
        "to": f"{wish.to_kind} {name}".strip(),
        "to_team_id": to_team,
        "ends_at": wish.ends_at,
    }
    await visit.record("access.given", "things", thing.id, after=after)
    return grant_id


def check_may_share(visit: Visit, thing: Thing, wish: GrantWish) -> None:
    """With another team, or with everyone."""
    if not thing.is_ours:
        raise NotAllowed(f"This belongs to the team {thing.owner}. You can only choose among your own people.")
    visit.access.check(Permission.ACCESS_MANAGE)
    if wish.may != "use":
        raise Invalid("Only your own people can manage it or approve its use.")
    if not thing.is_approved:
        raise Conflict("Nobody has approved it yet, so only your team can use it.")


async def take_back(visit: Visit, thing_id: UUID, grant_id: UUID) -> None:
    thing = await find_to_manage(visit, thing_id)
    grants = await rows.list_grants(visit.connection, visit.team_id, thing_id)
    grant = next((grant for grant in grants if grant.id == grant_id), None)
    if grant is None:
        raise NotFound("Nobody has this access any more.")
    if not grant.is_ours:
        raise NotAllowed(f"The team {thing.owner} gave this, so only they can take it back.")
    if grant.is_for_box:
        raise Conflict(f'This is access to the whole "{thing.box}". Take it back there.')
    await rows.take_back(visit.connection, visit.team_id, grant_id)
    before = {
        "thing": describe(thing),
        "may": grant.may,
        "to": f"{grant.to_kind} {grant.to_name or grant.to_team or ''}".strip(),
        "to_team_id": grant.to_team_id,
    }
    await visit.record("access.taken_back", "things", thing_id, before=before)


async def switch(visit: Visit, thing_id: UUID, *, is_kept: bool, is_listed: bool) -> None:
    """is_kept: in this team, only those have it whom somebody chooses. is_listed: other teams may see it and ask."""
    thing = await find_to_manage(visit, thing_id)
    was_kept = await rows.is_kept_itself(visit.connection, visit.team_id, thing_id)
    if is_listed != thing.is_listed:
        if not thing.is_ours:
            raise NotAllowed(f"Only the team {thing.owner} can say who sees it.")
        await rows.list_for_others(visit.connection, visit.team_id, thing_id, is_listed=is_listed)
    await rows.keep(visit.connection, visit.team_id, thing_id, is_kept=is_kept)
    before = {"thing": describe(thing), "only_for_chosen": was_kept, "others_may_see_it": thing.is_listed}
    after = {"thing": describe(thing), "only_for_chosen": is_kept, "others_may_see_it": is_listed}
    if after != before:
        await visit.record("access.changed", "things", thing_id, before=before, after=after)


async def ask(visit: Visit, thing_id: UUID, application_id: UUID | None, days: int | None, note: str) -> UUID:
    """For oneself, or for an application of the team. Whoever manages the thing decides."""
    thing = await find_thing(visit, thing_id)
    to_kind: Receiver = "person" if application_id is None else "application"
    to_id = application_id or visit.person.id
    name = await rows.find_receiver(visit.connection, to_kind, visit.team_id, to_id)
    if name is None:
        raise NotFound("There is no such application in this team.")
    if application_id is None and thing.is_mine:
        raise Conflict("You have it already.")

    # The owner has given it to them, and still they do not have it? Then their own team keeps it for others.
    receiver = {"role_id": visit.access.role_id, f"{to_kind}_id": to_id}
    is_kept_here = await rows.is_opened_for(visit.connection, visit.team_id, thing_id, **receiver)
    decided_in = visit.team_id if is_kept_here else thing.owner_id
    wish = MoreAccess(
        thing_id=thing_id,
        thing_kind=thing.kind,
        thing=thing.name,
        to_kind=to_kind,
        to_id=to_id,
        to_name=name,
        days=days,
    )
    request_id = await requests.add_request(
        visit.connection, visit.team_id, visit.person.id, wish, note, decided_in=decided_in
    )
    if request_id is None:
        raise Conflict("Somebody asked for this already, and nobody has decided yet.")
    after = {**wish.model_dump(mode="json"), "note": note}
    await visit.record("request.created", "change_requests", request_id, after=after)
    return request_id


async def give_as_asked(visit: Visit, from_team: UUID, wish: MoreAccess) -> None:
    """What the approval of a request does. The one who decides must be somebody who could have given it anyway."""
    thing = await find_to_manage(visit, wish.thing_id)
    if from_team != visit.team_id and not (thing.is_ours and thing.is_approved):
        raise Conflict("This is not yours to give any more. Refuse it instead.")
    name = await rows.find_receiver(visit.connection, wish.to_kind, from_team, wish.to_id)
    if name is None:
        raise Conflict("Whoever should get it is not in that team any more. Refuse it instead.")
    ends_at = None if wish.days is None else datetime.now(UTC) + timedelta(days=wish.days)
    grant = GrantWish("use", wish.to_kind, from_team, wish.to_id, ends_at)
    await write_grant(visit, thing, grant, from_team, name)


def describe(thing: Thing) -> str:
    return f"{NAMES[thing.kind]} {thing.name}"
