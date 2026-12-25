"""Make keys, change them and revoke them. Each change is recorded in the same transaction."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.keys import NewKey, make_key
from control_plane.domain.problems import Conflict, NotFound
from control_plane.repositories import keys as rows
from control_plane.repositories.audit import Actor, record
from control_plane.repositories.key_rules import read_rules
from control_plane.repositories.keys import WorkingKey
from control_plane.services.applications import find_application
from control_plane.services.key_rules import check_key_of_application
from control_plane.services.members import find_role_to_give
from control_plane.services.visit import Visit


@dataclass(frozen=True)
class KeyWish:
    """What a new key should be able to do."""

    application: str  # its name. For a person's own key, only a word for the reports
    environment: str
    role_id: UUID | None  # None: a person's own key, which always has the role of its owner
    application_id: UUID | None = None  # None: a person's own key
    owner_id: UUID | None = None  # that person
    name: str = ""  # empty: named after its application
    uses: Sequence[str] = field(default=("models",))
    rpm_limit: int | None = None
    expires_at: datetime | None = None


async def create_key(
    connection: AsyncConnection, actor: Actor, team_id: UUID, wish: KeyWish, key: NewKey | None = None
) -> tuple[UUID, NewKey]:
    """Return its id and the key. The secret exists only here: show it to its owner once.

    key: one that its owner has already, from a setting. Everybody else gets a new one.
    """
    key = key or make_key()
    details: dict[str, object] = {
        **vars(wish),
        "name": wish.name or wish.application,
        "uses": list(wish.uses),
        "owner_kind": "application" if wish.owner_id is None else "person",
        "prefix": key.prefix,
    }
    key_id = await rows.add_key(connection, {**details, "team_id": team_id, "key_hash": key.hash})
    await record(connection, actor, "key.created", "api_keys", key_id, details, team_id)
    return key_id, key


async def revoke_by_prefix(connection: AsyncConnection, actor: Actor, team_id: UUID, prefix: str) -> int:
    """For the terminal. Return how many keys were revoked: usually one, and none if no working key begins like this."""
    revoked = await rows.revoke_by_prefix(connection, team_id, prefix)
    for key_id in revoked:
        await record(connection, actor, "key.revoked", "api_keys", key_id, {"prefix": prefix}, team_id)
    return len(revoked)


async def change_key(visit: Visit, key_id: UUID, name: str, rpm_limit: int | None) -> None:
    key = await find_working_key(visit, key_id)
    await rows.change_key(visit.connection, visit.team_id, key_id, name, rpm_limit)
    before: dict[str, object] = {"name": key.name, "rpm_limit": key.rpm_limit}
    after: dict[str, object] = {"name": name, "rpm_limit": rpm_limit}
    await visit.record("key.changed", "api_keys", key_id, before=before, after=after)


async def renew_key(visit: Visit, key_id: UUID, hours: int) -> tuple[UUID, NewKey]:
    """Return the id of the new key, and the key. It lives as long as the old one did, if the rules allow it."""
    old = await rows.find_key_to_renew(visit.connection, visit.team_id, key_id)
    if old is None:
        raise NotFound("There is no such key of an application that still works.")
    if old.is_renewed:
        raise Conflict("There is a new key for this one already. If it is lost, renew the new one.")
    if old.is_off:
        raise Conflict("Its application is switched off.")
    role = await find_role_to_give(visit, old.role_id)
    longest = (await read_rules(visit.connection)).application_days
    days = longest if old.expires_at is None else max(1, (old.expires_at - old.created_at).days)
    if days is not None and longest is not None:
        days = min(days, longest)
    await check_key_of_application(visit, await find_application(visit, old.application_id), days)
    wish = KeyWish(
        application=old.application,
        application_id=old.application_id,
        environment=old.environment,
        role_id=role.id,
        name=old.name,
        uses=old.uses,
        rpm_limit=old.rpm_limit,
        expires_at=None if days is None else datetime.now(UTC) + timedelta(days=days),
    )
    new_id, key = await create_key(visit.connection, visit.actor, visit.team_id, wish)
    await rows.end_key(visit.connection, visit.team_id, key_id, new_id, hours)
    after = {"name": old.name, "new_key": key.prefix, "hours_left": hours}
    await visit.record("key.renewed", "api_keys", key_id, before={"prefix": old.prefix}, after=after)
    return new_id, key


async def revoke_key(visit: Visit, key_id: UUID, *, only_own: bool = False) -> None:
    """There is no way back. Whoever needs access again gets a new key.

    Also a key that may do more than this person: a leaked one has to be stopped by whoever hears of it first.
    """
    key = await find_working_key(visit, key_id)
    if only_own and key.owner_id != visit.person.id:
        raise NotFound("You have no such key that still works.")
    await rows.revoke_key(visit.connection, visit.team_id, key_id)
    await visit.record("key.revoked", "api_keys", key_id, before={"name": key.name, "prefix": key.prefix})


async def find_working_key(visit: Visit, key_id: UUID) -> WorkingKey:
    key = await rows.find_working_key(visit.connection, visit.team_id, key_id)
    if key is None:
        raise NotFound("There is no such key that still works.")
    return key
