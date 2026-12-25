"""Groups of checks, and the policies that say when they run."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from control_plane.domain.checks import ASKS, GuardrailCheck, to_store
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Conflict, Invalid, NotFound
from control_plane.repositories import guardrails as rows
from control_plane.repositories.guardrails import GuardrailGroup, NewGroup, NewPolicy, Policy
from control_plane.services.visit import Visit


async def create_group(visit: Visit, wish: NewGroup) -> UUID:
    await check_group_name(visit, wish.name)
    await check_who_is_asked(visit, wish.checks)
    group_id = await rows.add_group(visit.connection, visit.team_id, wish)
    await visit.record("guardrail.group_created", "guardrail_groups", group_id, after=describe_group(wish))
    return group_id


async def change_group(visit: Visit, group_id: UUID, wish: NewGroup) -> None:
    old = await find_own_group(visit, group_id)
    await check_group_name(visit, wish.name, except_for=group_id)
    await check_who_is_asked(visit, wish.checks, old.checks or [])
    await rows.change_group(visit.connection, visit.team_id, group_id, wish)
    before = describe_group(NewGroup(old.name, old.description, old.checks or []))
    await visit.record(
        "guardrail.group_changed", "guardrail_groups", group_id, before=before, after=describe_group(wish)
    )


async def remove_group(visit: Visit, group_id: UUID) -> None:
    old = await find_own_group(visit, group_id)
    try:
        await rows.remove_group(visit.connection, visit.team_id, group_id)
    except IntegrityError as problem:
        raise Conflict("A policy uses this group, here or in a team that you share it with.") from problem
    before = describe_group(NewGroup(old.name, old.description, old.checks or []))
    await visit.record("guardrail.group_removed", "guardrail_groups", group_id, before=before)


async def find_own_group(visit: Visit, group_id: UUID) -> GuardrailGroup:
    for group in await rows.list_groups(visit.connection, visit.team_id):
        if group.id == group_id and group.owner is None:
            return group
    raise NotFound("Your team has no such group.")


async def check_group_name(visit: Visit, name: str, except_for: UUID | None = None) -> None:
    for group in await rows.list_groups(visit.connection, visit.team_id):
        if group.owner is None and group.name == name and group.id != except_for:
            raise Conflict(f'There is a group with the name "{name}" already.')


async def check_who_is_asked(visit: Visit, checks: list[GuardrailCheck], old: Sequence[GuardrailCheck] = ()) -> None:
    """The texts of the team go there. So it must be a model or service that was approved, and that the team may use."""
    known = {check.model_id for check in old}  # one that was taken back since may stay
    new = [check for check in checks if check.model_id and check.model_id not in known]
    if not new:
        return
    can_check = await rows.read_who_can_check(visit.connection, visit.team_id)
    for check in new:
        if check.model_id is None or can_check.get(check.model_id) != ASKS[check.kind]:
            raise Invalid(
                "A check can ask a moderation model, or a web service that takes a text with POST or PUT. "
                "It must be approved, and your team must be allowed to use it."
            )


async def create_policy(visit: Visit, wish: NewPolicy) -> UUID:
    group = await check_policy(visit, wish)
    policy_id = await rows.add_policy(visit.connection, visit.team_id, wish)
    after = describe_policy(wish, group)
    await visit.record("guardrail.policy_created", "policies", policy_id, after=after)
    return policy_id


async def change_policy(visit: Visit, policy_id: UUID, wish: NewPolicy) -> None:
    old = await find_policy(visit, policy_id)
    check_may_cover(visit, old.covers)
    group = await check_policy(visit, wish, old)
    await rows.change_policy(visit.connection, visit.team_id, policy_id, wish)
    before, after = describe_policy(old, old.group_name), describe_policy(wish, group)
    await visit.record("guardrail.policy_changed", "policies", policy_id, before=before, after=after)


async def remove_policy(visit: Visit, policy_id: UUID) -> None:
    old = await find_policy(visit, policy_id)
    check_may_cover(visit, old.covers)
    await rows.remove_policy(visit.connection, visit.team_id, policy_id)
    before = describe_policy(old, old.group_name)
    await visit.record("guardrail.policy_removed", "policies", policy_id, before=before)


async def find_policy(visit: Visit, policy_id: UUID) -> Policy:
    for policy in await rows.list_policies(visit.connection, visit.team_id):
        if policy.id == policy_id:
            return policy
    raise NotFound("Your team has no such policy.")


async def check_policy(visit: Visit, wish: NewPolicy, old: Policy | None = None) -> str:
    """Return the name of its group."""
    check_may_cover(visit, wish.covers)
    if (wish.covers == "chosen") != bool(wish.chosen_teams):
        raise Invalid("Choose the teams that the policy is for, or let it count for all.")
    for policy in await rows.list_policies(visit.connection, visit.team_id):
        if policy.name == wish.name and (old is None or policy.id != old.id):
            raise Conflict(f'There is a policy with the name "{wish.name}" already.')
    if old is not None and wish.group_id == old.group_id:
        return old.group_name  # also if the group was taken back since. Otherwise nobody could switch the policy off
    for group in await rows.list_groups(visit.connection, visit.team_id):
        if group.id == wish.group_id and group.has_team:
            return group.name
    raise NotFound("Your team has no such group.")


def check_may_cover(visit: Visit, covers: str) -> None:
    """A rule for other teams needs a right that only people of the Platform team can have."""
    if covers != "own":
        visit.access.check(Permission.PLATFORM_GUARDRAILS_MANAGE)


def describe_group(group: NewGroup) -> dict[str, object]:
    return {"name": group.name, "description": group.description, "checks": to_store(group.checks)}


def describe_policy(policy: NewPolicy | Policy, group: str) -> dict[str, object]:
    described: dict[str, object] = {
        "name": policy.name,
        "group": group,
        "covers": policy.covers,
        "places": policy.places,
        "is_on": policy.is_on,
        "only_watches": policy.only_watches,
    }
    if policy.chosen_teams:
        described["chosen_teams"] = [str(team) for team in policy.chosen_teams]
    if policy.only_for:
        described["only_for"] = to_store(policy.only_for)
    if policy.exceptions:
        described["exceptions"] = to_store(policy.exceptions)
    if policy.message:
        described["message"] = policy.message
    return described
