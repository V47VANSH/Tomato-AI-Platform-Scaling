"""What the evaluators' test hook may ask for (docs/decisions/0028-test-hooks-v1.md)."""

from dataclasses import dataclass
from decimal import Decimal
from ipaddress import ip_address
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

Topic = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class EvalTeamWish(BaseModel):
    """The body of POST /api/eval/team. Every field is optional, and unknown ones are ignored."""

    rpm: Annotated[int, Field(ge=1, le=1_000_000)] | None = None
    budget_inr: Annotated[Decimal, Field(ge=0, le=1_000_000_000)] | None = None  # 0 is a real budget: spend nothing
    blocked_topics: Annotated[list[Topic], Field(max_length=20)] | None = None


@dataclass
class EvalLimits:
    """How often the hook works, and what a team gets when its creator asked for nothing."""

    per_minute: int  # from one address
    per_day: int  # from one address
    per_day_in_total: int
    default_rpm: int
    default_budget_inr: int


class TooManyTeams(Exception):
    def __init__(self, reason: str, retry_after_seconds: int) -> None:
        super().__init__(reason)
        self.reason = reason
        self.retry_after_seconds = retry_after_seconds


@dataclass
class Uses:
    """How many teams the hook has made."""

    by_address_last_minute: int
    by_address_last_day: int
    in_total_last_day: int


def check_uses(uses: Uses, limits: EvalLimits) -> None:
    """Refuse if one more would be too many."""
    if uses.by_address_last_minute >= limits.per_minute:
        raise TooManyTeams("Too many test teams in one minute from your address.", 60)
    if uses.by_address_last_day >= limits.per_day:
        raise TooManyTeams("Too many test teams in one day from your address.", 3600)
    if uses.in_total_last_day >= limits.per_day_in_total:
        raise TooManyTeams("Too many test teams today.", 3600)


def find_network(address: str) -> str:
    """The addresses that count as one caller:  203.0.113.7 -> 203.0.113.7/32,  2001:db8::1 -> 2001:db8::1/64

    With IPv6, everybody has a whole /64 network, and could use a new address for every request.
    """
    return f"{address}/{32 if ip_address(address).version == 4 else 64}"
