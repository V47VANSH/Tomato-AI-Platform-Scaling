"""May this person do this in this team? Nothing else in the control plane decides that."""

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from control_plane.domain.permissions import Permission
from control_plane.domain.problems import NotAllowed

NEEDS_EMAILS = {
    Permission.MEMBERS_MANAGE,
    Permission.APPLICATION_KEYS_MANAGE,
    Permission.GUARDRAILS_EDIT,
    Permission.BUDGETS_EDIT,
    Permission.PLATFORM_PEOPLE_MANAGE,
}


@dataclass(frozen=True)
class Access:
    """What a person may do in one team at this moment. Read again for every request, so a lost role counts at once."""

    team_id: UUID
    permissions: frozenset[str]  # of the one role that the person has there
    role_id: UUID | None = None  # None: somebody of the Platform team who only looks

    def allows(self, permission: Permission) -> bool:
        return permission in self.permissions

    @property
    def sees_emails(self) -> bool:
        """Whoever only looks sees names. An email address is needed to manage people, or to name one in a rule."""
        return not NEEDS_EMAILS.isdisjoint(self.permissions)

    def check(self, permission: Permission) -> None:
        if not self.allows(permission):
            raise NotAllowed(f'Your role in this team does not include "{permission}".')

    def check_may_give(self, permissions: Iterable[str]) -> None:
        """Nobody gives away a right that they do not have: not by putting it into a role, a person's role or a key."""
        missing = sorted(set(permissions) - self.permissions)
        if missing:
            raise NotAllowed(f"You can only give rights that you have yourself. Missing: {', '.join(missing)}.")

    def check_may_change(self, permissions: Iterable[str]) -> None:
        """Nobody changes or removes a person or a role that may do more than they do."""
        missing = sorted(set(permissions) - self.permissions)
        if missing:
            raise NotAllowed(f"This includes rights that you do not have yourself: {', '.join(missing)}.")
