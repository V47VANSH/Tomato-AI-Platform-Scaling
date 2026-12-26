"""Servers with tools that a model can ask for (docs/decisions/0053-tool-servers-v1.md)."""

import json
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

from control_plane.domain.provider_accounts import DataLevel

# "remote" speaks MCP, "openapi" is an ordinary web service, and "virtual" is a team's own choice of tools from others.
ServerKind = Literal["remote", "openapi", "virtual"]
SignInKind = Literal["key", "person"]  # everybody uses the company's key, or signs in there themselves
Effect = Literal["read", "write", "destroy", "unknown"]  # what a call does to the world, the mildest first
EFFECTS: list[Effect] = ["read", "write", "destroy", "unknown"]

OUR_OWN_SERVER = "tomato"  # its address at the tool gateway answers questions about the platform (docs/decisions/0068)

MOST_TOOLS = 200  # of one server. A model gets worse at choosing long before that
LONGEST_DESCRIPTION = 4000
LONGEST_SCHEMA = 30_000  # letters, as JSON. All gateways keep it in memory

ToolName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]{1,128}$")]


class ServiceCall(BaseModel):
    """How a tool of an ordinary web service is called."""

    method: str
    path: str  # with the names of values in it: "/orders/{order_id}"
    query: list[str]  # the values that stand behind the "?"


class FoundTool(BaseModel):
    """What a server says about one of its tools."""

    name: str
    description: str
    input_schema: dict[str, Any]
    effect: Effect  # as it claims
    call: ServiceCall | None = None  # None: its server speaks MCP


class Look(BaseModel):
    """problem: why the server did not answer, in words for people. Empty: it did."""

    problem: str
    tools: list[FoundTool]


class SignInStep(BaseModel):
    """What the gateway answers when somebody signs in at a tool server. problem: for people. Empty: it worked."""

    problem: str = ""
    is_over: bool = False  # it can never be renewed again
    address: str = ""  # where the browser has to go
    sealed: str = ""  # only a gateway can open it
    ends_at: datetime | None = None  # None: nobody said


class Tool(BaseModel):
    """What one person marks, and another one approves."""

    name: str
    description: str  # what the model reads
    input_schema: dict[str, Any]
    says_effect: Effect
    effect: Effect
    needs_approval: bool  # a person looks at each call
    call: ServiceCall | None


class Marks(BaseModel):
    """What somebody of the team decides about a tool."""

    enabled: bool
    effect: Effect
    needs_approval: bool
    own_description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None = Field(
        default=None, max_length=LONGEST_DESCRIPTION
    )  # None: that of the server


def is_looser(new: Marks, old: Marks) -> bool:
    """Whether a second person has to look again. Everything stricter counts at once."""
    return (
        EFFECTS.index(new.effect) < EFFECTS.index(old.effect)
        or (old.needs_approval and not new.needs_approval)
        or new.own_description != old.own_description  # the model does what these words say
    )


class NewServer(BaseModel):
    url: str
    data_level: DataLevel  # the most sensitive data that may be sent there
    header_names: list[str]  # sent besides the key
    sign_in: SignInKind = "key"


def sort_out(found: list[FoundTool]) -> tuple[list[FoundTool], list[str]]:
    """Return the tools that we can take, and the names of the others."""
    good: list[FoundTool] = []
    left_out: list[str] = []
    for tool in found:
        is_known = any(tool.name == other.name for other in good)
        is_named_well = len(tool.name) <= 128 and tool.name.replace("_", "").replace("-", "").replace(".", "").isalnum()
        fits = len(json.dumps(tool.input_schema)) <= LONGEST_SCHEMA and tool.input_schema.get("type") == "object"
        if is_known or not (is_named_well and tool.name.isascii() and fits) or len(good) == MOST_TOOLS:
            left_out.append(tool.name[:128])
            continue
        good.append(tool.model_copy(update={"description": tool.description[:LONGEST_DESCRIPTION]}))
    return good, left_out
