"""What stands in the file. Names instead of ids, because people read and write it, and because the same file should fit
another team. It has no secret and no key.

A part that is not in the file is left alone. An unknown word is refused, so that a typing mistake is not just ignored.
"""

from collections import Counter
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from control_plane.api.applications import Description
from control_plane.api.forms import Email, Name, Slug
from control_plane.api.limits import LimitForm
from control_plane.api.routes import RouteName
from control_plane.api.skills import SkillForm
from control_plane.api.tool_rules import ToolRuleForm
from control_plane.domain.checks import Action, CheckKind, Conditions, Covers, Pattern, Place, Value
from control_plane.domain.guardrails import Guardrails
from control_plane.domain.networks import read_network
from control_plane.domain.provider_accounts import DataLevel
from control_plane.domain.route_rules import Rules
from control_plane.repositories.kept import Readers
from control_plane.repositories.routes import Strategy

STRICT = ConfigDict(extra="forbid")
OtherName = Annotated[str, StringConstraints(min_length=1, max_length=200)]  # of a thing that another team may own


class ApplicationItem(BaseModel):
    model_config = STRICT

    name: Slug
    description: Description = ""
    owner: Email | None = None  # who answers for it
    is_disabled: bool = False
    is_limited: bool = False
    data_level: DataLevel | None = None
    networks: Annotated[list[Annotated[str, AfterValidator(read_network)]], Field(max_length=20)] = []
    keeps_texts: bool = True
    text_readers: Readers = "role"


class TargetItem(BaseModel):
    model_config = STRICT

    model: OtherName
    weight: Annotated[int, Field(ge=0, le=100)] = 1
    rules: Rules = Rules()


class ShadowItem(BaseModel):
    model_config = STRICT

    model: OtherName
    percent: Annotated[int, Field(ge=1, le=100)]


class RouteItem(BaseModel):
    model_config = STRICT

    name: RouteName
    strategy: Strategy
    keeps_model_s: Annotated[int, Field(ge=0, le=3600)] = 0
    slow_after_ms: Annotated[int, Field(ge=0, le=60_000)] = 0
    is_personal: bool = False
    # The first choice first. Empty only for a route that has lost all its models since, so that its file still fits.
    targets: Annotated[list[TargetItem], Field(max_length=10)]
    shadow: ShadowItem | None = None  # a model that gets copies


class CheckItem(BaseModel):
    model_config = STRICT

    kind: CheckKind
    when_found: Action = "refuse"
    if_it_fails: Literal["refuse", "pass"] = "refuse"
    values: Annotated[list[Value], Field(max_length=200)] = []
    patterns: Annotated[list[Pattern], Field(max_length=20)] = []
    longest: Annotated[int, Field(ge=0, le=10_000_000)] = 0
    model: OtherName | None = None  # whom to ask


class GroupItem(BaseModel):
    model_config = STRICT

    name: Slug
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    checks: Annotated[list[CheckItem], Field(min_length=1, max_length=20)]


class PolicyItem(BaseModel):
    model_config = STRICT

    name: Name
    group: OtherName
    covers: Covers = "own"
    chosen_teams: Annotated[list[UUID], Field(max_length=200)] = []  # by their ids: a team does not see the others
    places: Annotated[list[Place], Field(min_length=1, max_length=5)]
    is_on: bool = True
    only_watches: bool = False
    only_for: Conditions = []
    exceptions: Conditions = []
    message: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


class LimitItem(LimitForm):
    model_config = STRICT


class ToolRuleItem(ToolRuleForm):
    model_config = STRICT


class SkillItem(SkillForm):
    model_config = STRICT

    name: Slug


class SettingsFile(BaseModel):
    model_config = STRICT

    format: Literal[1] = 1
    team: str = ""  # from which it was taken. Only for whoever reads the file

    applications: Annotated[list[ApplicationItem], Field(max_length=500)] | None = None
    guardrails: Guardrails | None = None
    guardrail_groups: Annotated[list[GroupItem], Field(max_length=500)] | None = None
    policies: Annotated[list[PolicyItem], Field(max_length=500)] | None = None
    limits: Annotated[list[LimitItem], Field(max_length=500)] | None = None
    tool_rules: Annotated[list[ToolRuleItem], Field(max_length=500)] | None = None
    routes: Annotated[list[RouteItem], Field(max_length=500)] | None = None
    default_route: RouteName | Literal[""] | None = None  # "": the one that all teams share
    skills: Annotated[list[SkillItem], Field(max_length=200)] | None = None
    text_days: Annotated[int, Field(ge=0, le=7)] | None = None

    @model_validator(mode="after")
    def names_are_unique(self) -> Self:
        """Otherwise the second one would silently win."""
        for part in ("applications", "guardrail_groups", "policies", "limits", "tool_rules", "routes", "skills"):
            names = Counter(item.name for item in getattr(self, part) or [])
            twice = [name for name, times in names.items() if times > 1]
            if twice:
                raise ValueError(f'"{twice[0]}" stands twice in "{part}".')
        return self
