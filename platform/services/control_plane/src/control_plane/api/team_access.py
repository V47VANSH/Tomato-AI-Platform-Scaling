"""The kinds of rule that the pages of a team share."""

from dataclasses import dataclass

from fastapi import params

from control_plane.api.person_access import PersonAccess
from control_plane.domain.permissions import Permission


@dataclass(frozen=True)
class TeamRules:
    access: PersonAccess

    @property
    def may_look(self) -> params.Depends:
        """Every member, and people of the Platform team who may read all settings."""
        return self.access.in_team(None, platform=Permission.PLATFORM_SETTINGS_READ)

    @property
    def may_see_usage(self) -> params.Depends:
        """Usage, cost and traces, never the text of a message."""
        return self.access.in_team(Permission.USAGE_READ, platform=Permission.PLATFORM_USAGE_READ)

    @property
    def may_belong(self) -> params.Depends:
        """Every member, and nobody else."""
        return self.access.in_team(None)

    def may(self, permission: Permission) -> params.Depends:
        """Members with this right. To run the platform is not enough to change anything in a team."""
        return self.access.in_team(permission)
