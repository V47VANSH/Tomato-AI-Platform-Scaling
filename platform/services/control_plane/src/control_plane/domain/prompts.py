"""What a saved prompt says, and which words in it are filled in with each request (docs/decisions/0065)."""

import json
import re
from collections.abc import Mapping, Sequence
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

from control_plane.domain.problems import Invalid

PRODUCTION = "production"  # the label that callers get who name none
SERVED_VERSIONS = 20  # of one prompt reach the gateways: the newest, and besides them each one with a label
LONGEST_PROMPT = 50_000  # letters, all messages together. All gateways keep it in memory
LONGEST_SCHEMA = 30_000

VARIABLE = re.compile(
    r"\{\{\s*([A-Za-z][A-Za-z0-9_]{0,59})\s*\}\}"
)  # "Hello {{ name }}". The gateway has the same rule

VariableName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,59}$")]
Label = Annotated[str, StringConstraints(max_length=60, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]


class PromptMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: Annotated[str, StringConstraints(min_length=1, max_length=LONGEST_PROMPT)]


class PromptVariable(BaseModel):
    name: str
    usual: str | None  # None: a caller has to say it


class PromptText(BaseModel):
    """Everything of a version that decides about the answer."""

    messages: Annotated[list[PromptMessage], Field(min_length=1, max_length=50)]
    model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    temperature: Annotated[float, Field(ge=0, le=2, multiple_of=0.01)] | None = None
    max_tokens: Annotated[int, Field(ge=1, le=1_000_000)] | None = None
    answer_schema: dict[str, Any] | None = None


def find_variables(messages: Sequence[PromptMessage], usual: Mapping[str, str]) -> list[PromptVariable]:
    """In the order in which they first appear."""
    names = list(dict.fromkeys(name for message in messages for name in VARIABLE.findall(message.content)))
    if unknown := sorted(usual.keys() - set(names)):
        raise Invalid(f'The text has no variable "{unknown[0]}".')
    return [PromptVariable(name=name, usual=usual.get(name)) for name in names]


def check_size(prompt: PromptText) -> None:
    if sum(len(message.content) for message in prompt.messages) > LONGEST_PROMPT:
        raise Invalid(f"All messages together have at most {LONGEST_PROMPT:,} letters.")
    if prompt.answer_schema is not None and len(json.dumps(prompt.answer_schema)) > LONGEST_SCHEMA:
        raise Invalid(f"The schema has at most {LONGEST_SCHEMA:,} letters.")
