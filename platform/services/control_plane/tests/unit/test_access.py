import uuid
from dataclasses import FrozenInstanceError

import pytest
from control_plane.domain.access import Access
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import NotAllowed

TEAM = uuid.uuid4()


def access(*permissions: str) -> Access:
    return Access(TEAM, frozenset(permissions))


def test_a_role_allows_exactly_its_permissions() -> None:
    viewer = access("usage.read", "tools.use")
    allowed = {permission for permission in Permission if viewer.allows(permission)}
    assert allowed == {Permission.USAGE_READ, Permission.TOOLS_USE}


def test_a_check_passes_or_names_what_is_missing() -> None:
    access("budgets.edit").check(Permission.BUDGETS_EDIT)
    with pytest.raises(NotAllowed, match=r'does not include "budgets\.edit"'):
        access("usage.read").check(Permission.BUDGETS_EDIT)


def test_nothing_can_be_added_later() -> None:
    with pytest.raises(FrozenInstanceError):
        access().permissions = frozenset({"members.manage"})  # type: ignore[misc]


def test_a_role_without_permissions_allows_nothing() -> None:
    assert not any(access().allows(permission) for permission in Permission)


@pytest.mark.parametrize(
    "given",
    [
        [],
        ["usage.read"],
        ["usage.read", "members.manage"],
        ["members.manage", "usage.read", "usage.read"],
    ],
)
def test_what_a_person_has_can_be_given(given: list[str]) -> None:
    access("usage.read", "members.manage").check_may_give(given)


def test_what_a_person_lacks_cannot_be_given_and_is_named() -> None:
    giver = access("usage.read", "members.manage")
    with pytest.raises(NotAllowed) as refusal:
        giver.check_may_give(["usage.read", "routes.edit", "budgets.edit"])
    assert str(refusal.value) == "You can only give rights that you have yourself. Missing: budgets.edit, routes.edit."


@pytest.mark.parametrize("theirs", [[], ["usage.read"], ["usage.read", "members.manage"]])
def test_who_may_do_no_more_than_i_do_can_be_changed(theirs: list[str]) -> None:
    access("usage.read", "members.manage").check_may_change(theirs)


def test_who_may_do_more_than_i_do_cannot_be_changed() -> None:
    changer = access("usage.read", "members.manage")
    with pytest.raises(NotAllowed) as refusal:
        changer.check_may_change(["usage.read", "routes.edit", "budgets.edit"])
    assert str(refusal.value) == "This includes rights that you do not have yourself: budgets.edit, routes.edit."


def test_platform_permissions_are_recognised_by_their_name() -> None:
    assert Permission.PLATFORM_TEAMS_MANAGE.is_platform
    assert not Permission.MEMBERS_MANAGE.is_platform
    assert {permission for permission in Permission if permission.is_platform} == {
        permission for permission in Permission if permission.name.startswith("PLATFORM_")
    }
