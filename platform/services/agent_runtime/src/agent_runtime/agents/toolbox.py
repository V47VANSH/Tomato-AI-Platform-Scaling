"""What an agent can do in one run, as functions that a model can call."""

import hashlib
import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from agent_runtime.agents.gateway import Gateway, ToolDescription
from agent_runtime.agents.storage import Run, Thing
from agent_runtime.customers import desk

LONGEST_NAME = 64  # providers refuse longer ones
READ_SKILL = "read_skill"
REMEMBER = "remember"
ASK = "ask"  # the beginning of the name of a helper


@dataclass(frozen=True)
class Action:
    """What stands behind the name of a function."""

    kind: Literal["tool", "helper", "skill", "memory", "customer"]
    server: str = ""  # only for a tool that the gateway calls
    tool: str = ""
    helper: Thing | None = None


@dataclass(frozen=True)
class Toolbox:
    actions: dict[str, Action]
    functions: list[dict[str, Any]]  # as a request to a model describes them
    skills: dict[str, Thing]


async def open_toolbox(gateway: Gateway, run: Run, things: Sequence[Thing]) -> Toolbox:
    """Of the tools only those that somebody has chosen for this version, and that the gateway shows to this caller."""
    actions: dict[str, Action] = {}
    functions = []

    def add(name: str, action: Action, description: str, schema: dict[str, Any]) -> None:
        actions[name] = action
        described = {"name": name, "description": description, "parameters": schema}
        functions.append({"type": "function", "function": described})

    for server, chosen in chosen_tools(things).items():
        for tool in await gateway.list_tools(run, server):
            if tool.name in chosen:
                add(name_function(server, tool.name), Action("tool", server, tool.name), *describe(tool))
    if run.customer_id is not None and run.serves_customers:
        for tool_name, (words, schema) in desk.FUNCTIONS.items():
            add(tool_name, Action("customer", tool=tool_name), words, schema)
    for thing in things:
        if thing.kind == "agent":
            words = f"Ask another agent for help: {thing.description}. It knows nothing about this conversation."
            schema = one_text("question", "Everything that it must know for the answer")
            add(name_function(ASK, thing.name), Action("helper", helper=thing), words, schema)
    skills = {thing.name: thing for thing in things if thing.kind == "skill"}
    if skills:
        schema = one_text("name", "Of the skill")
        schema["properties"]["name"]["enum"] = sorted(skills)
        add(READ_SKILL, Action("skill"), "Read how a kind of work is done here, before you do it", schema)
    if run.remembers:
        words = (
            "Note something for later conversations, such as a wish that will hold for long. Never health, religion, "
            "politics, passwords, or anything about other people."
        )
        add(REMEMBER, Action("memory"), words, one_text("note", "One short sentence"))
    return Toolbox(actions, functions, skills)


def chosen_tools(things: Iterable[Thing]) -> dict[str, set[str]]:
    """The names of the tools at each address."""
    chosen: dict[str, set[str]] = defaultdict(set)
    for thing in things:
        if thing.kind == "tool":
            server, _, tool = thing.name.partition("/")
            chosen[server].add(tool)
        elif thing.kind == "knowledge_base":
            chosen[thing.name].add("search")
    return dict(chosen)


def describe(tool: ToolDescription) -> tuple[str, dict[str, Any]]:
    return tool.description, tool.schema


def name_function(box: str, name: str) -> str:
    """Two servers can have a tool with the same name. Only letters, digits, "-" and "_" are allowed."""
    whole = re.sub(r"[^A-Za-z0-9_-]", "_", f"{box}__{name}")
    if len(whole) <= LONGEST_NAME:
        return whole
    return f"{whole[: LONGEST_NAME - 9]}_{hashlib.sha256(whole.encode()).hexdigest()[:8]}"


def one_text(name: str, description: str) -> dict[str, Any]:
    field = {"type": "string", "description": description}
    return {"type": "object", "properties": {name: field}, "required": [name], "additionalProperties": False}
