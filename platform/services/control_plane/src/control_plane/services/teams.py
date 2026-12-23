"""Create teams, and give and take their keys. Each change is recorded in the same transaction."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.keys import NewKey, make_key
from control_plane.repositories import teams as rows
from control_plane.repositories.audit import Actor, record


@dataclass(frozen=True)
class KeyWish:
    """What a new key of an application should be able to do."""

    application: str
    environment: str
    role: str = "Viewer"  # the fewest rights. Asking models needs none, only the use "models"
    rpm_limit: int | None = None
    expires_at: datetime | None = None


async def create_team(
    connection: AsyncConnection,
    actor: Actor,
    slug: str,
    name: str,
    shared_route: str | None = None,
    is_test: bool = False,
) -> UUID:
    """shared_route: the team's default route. Without one, it follows the shared route named "default"."""
    route_id = None if shared_route is None else await rows.find_shared_route(connection, shared_route)
    team_id = await rows.add_team(connection, slug=slug, name=name, default_route_id=route_id, is_test=is_test)
    details: dict[str, object] = {"slug": slug, "name": name, "default_route": shared_route, "is_test": is_test}
    await record(connection, actor, "team.created", "teams", team_id, details, team_id)
    return team_id


async def create_application_key(connection: AsyncConnection, actor: Actor, team_id: UUID, wish: KeyWish) -> NewKey:
    """The secret of the result exists only here. Show it to its owner once."""
    key = make_key()
    key_id = await rows.add_application_key(
        connection, team_id=team_id, prefix=key.prefix, key_hash=key.hash, uses=["models"], **vars(wish)
    )
    details = {"prefix": key.prefix, "uses": ["models"], **vars(wish)}
    await record(connection, actor, "key.created", "api_keys", key_id, details, team_id)
    return key


async def revoke_key(connection: AsyncConnection, actor: Actor, team_id: UUID, prefix: str) -> int:
    """Return how many keys were revoked: usually one, and none if there is no working key with this prefix.

    There is no way back. Whoever needs access again gets a new key.
    """
    revoked = await rows.revoke_keys(connection, team_id, prefix)
    for key_id in revoked:
        await record(connection, actor, "key.revoked", "api_keys", key_id, {"prefix": prefix}, team_id)
    return len(revoked)
