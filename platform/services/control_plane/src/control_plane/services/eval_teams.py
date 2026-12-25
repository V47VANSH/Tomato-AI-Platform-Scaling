"""The evaluators' test hook: a team with one key, without a login (docs/decisions/0028-test-hooks-v1.md)."""

import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncEngine

from control_plane.domain.eval_team import EvalLimits, EvalTeamWish, check_uses, find_network
from control_plane.repositories import eval_teams as rows
from control_plane.repositories.audit import Actor, record
from control_plane.repositories.roles import find_shared_role
from control_plane.services.applications import find_or_make
from control_plane.services.keys import KeyWish, create_key
from control_plane.services.teams import create_team

ACTOR = Actor("service", "test hook")
DAYS_A_KEY_WORKS = 7


class EvalTeams:
    def __init__(self, platform: AsyncEngine, limits: EvalLimits, shared_route: str) -> None:
        """shared_route: what the teams' requests use. "test" for pretend providers, "default" for real ones."""
        self._platform = platform
        self._limits = limits
        self._shared_route = shared_route

    async def create(self, wish: EvalTeamWish, caller_address: str) -> str:
        """Create everything in one transaction and return the key. Raises TooManyTeams."""
        rpm = wish.rpm or self._limits.default_rpm
        budget = Decimal(self._limits.default_budget_inr) if wish.budget_inr is None else wish.budget_inr
        name = f"eval-{secrets.token_hex(6)}"

        async with self._platform.begin() as connection:
            check_uses(await rows.count_uses(connection, find_network(caller_address)), self._limits)
            for old_team in await rows.disable_old_teams(connection, DAYS_A_KEY_WORKS):
                await record(connection, ACTOR, "team.disabled", "teams", old_team, {"status": "disabled"}, old_team)

            team_id = await create_team(
                connection, ACTOR, slug=name, name=name, shared_route=self._shared_route, is_test=True
            )
            await rows.add_policies(connection, team_id, budget, wish.blocked_topics or [])
            expires_at = datetime.now(UTC) + timedelta(days=DAYS_A_KEY_WORKS)
            role_id = await find_shared_role(connection, "Viewer")
            application = await find_or_make(connection, ACTOR, team_id, "evaluation")
            wish_for_key = KeyWish(
                application.name,
                "development",
                role_id,
                application_id=application.id,
                rpm_limit=rpm,
                expires_at=expires_at,
            )
            _, key = await create_key(connection, ACTOR, team_id, wish_for_key)
            # The entry that count_uses counts. It is on the platform's own chain, and says where the caller came from.
            details: dict[str, object] = {"rpm": rpm, "budget_inr": budget, "topics": len(wish.blocked_topics or [])}
            await record(
                connection, ACTOR, "team.created_by_hook", "teams", team_id, details, caller_address=caller_address
            )
        return key.secret
