"""What can be given, and to whom (docs/decisions/0041-one-way-to-give-access-v2.md)."""

from typing import Literal

Kind = Literal[
    "provider", "model", "route", "guardrail", "tool_server", "tool", "knowledge_base", "agent", "skill", "prompt"
]
May = Literal["use", "manage", "approve"]
Receiver = Literal["everyone", "team", "role", "person", "application"]

# Words for people. A box is given with everything in it.
NAMES: dict[Kind, str] = {
    "provider": "provider account",
    "model": "model",
    "route": "route",
    "guardrail": "guardrail group",
    "tool_server": "tool server",
    "tool": "tool",
    "knowledge_base": "knowledge base",
    "agent": "agent",
    "skill": "skill",
    "prompt": "prompt",
}
