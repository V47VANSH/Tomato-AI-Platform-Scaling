"""Create teams. Each change is recorded in the same transaction."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.repositories import teams as rows
from control_plane.repositories.audit import Actor, record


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
