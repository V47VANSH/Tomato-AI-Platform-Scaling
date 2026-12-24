"""Custom roles. owner: the team that a role belongs to, or None for a role that all teams share."""

from uuid import UUID

from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Conflict, Invalid, NotFound
from control_plane.repositories import roles as rows
from control_plane.repositories.roles import Role
from control_plane.services.visit import Visit


async def create_role(visit: Visit, owner: UUID | None, name: str, permissions: set[Permission]) -> UUID:
    check_fits(owner, permissions)
    visit.access.check_may_give(permissions)
    await check_name(visit, owner, name)
    role_id = await rows.add_role(visit.connection, owner, name, visit.person.id)
    await rows.add_permissions(visit.connection, owner, role_id, permissions)
    await visit.record("role.created", "roles", role_id, after=describe(name, permissions))
    return role_id


async def change_role(visit: Visit, owner: UUID | None, role_id: UUID, name: str, permissions: set[Permission]) -> None:
    """Counts at the next click of everybody who has it, and within a second for its keys."""
    old = await find_custom_role(visit, owner, role_id)
    had = set(old.permissions)
    check_fits(owner, permissions)
    visit.access.check_may_change(had)
    visit.access.check_may_give(permissions)
    await check_name(visit, owner, name, except_for=role_id)
    await rows.rename_role(visit.connection, role_id, name)
    await rows.remove_permissions(visit.connection, role_id, had - permissions)
    await rows.add_permissions(visit.connection, owner, role_id, permissions - had)
    before, after = describe(old.name, had), describe(name, permissions)
    await visit.record("role.changed", "roles", role_id, before=before, after=after)


async def remove_role(visit: Visit, owner: UUID | None, role_id: UUID) -> None:
    role = await find_custom_role(visit, owner, role_id)
    visit.access.check_may_change(role.permissions)
    people, keys = await rows.count_users(visit.connection, role_id)
    if people:
        raise Conflict(f"This role has {people} people. Give them another one first.")
    if keys:
        raise Conflict("Keys were made with this role, and their history names it. Take its rights away instead.")
    await rows.remove_role(visit.connection, role_id)
    await visit.record("role.removed", "roles", role_id, before=describe(role.name, role.permissions))


async def find_custom_role(visit: Visit, owner: UUID | None, role_id: UUID) -> Role:
    role = await rows.find_role_of_owner(visit.connection, owner, role_id)
    if role is None:
        raise NotFound("There is no such role here.")
    if role.is_default:
        raise Conflict("The default roles are the same in every team and never change. Make a role of your own.")
    return role


def check_fits(owner: UUID | None, permissions: set[Permission]) -> None:
    """The rights of the platform exist only in the Platform team, so a role for all teams cannot have them."""
    if owner is None and any(permission.is_platform for permission in permissions):
        raise Invalid("A role for all teams cannot have rights of the Platform team.")


async def check_name(visit: Visit, owner: UUID | None, name: str, except_for: UUID | None = None) -> None:
    if await rows.is_name_taken(visit.connection, owner, name, except_for):
        raise Conflict(f'There is a role with the name "{name}" already.')


def describe(name: str, permissions: set[Permission] | list[Permission]) -> dict[str, object]:
    return {"name": name, "permissions": sorted(permissions)}
