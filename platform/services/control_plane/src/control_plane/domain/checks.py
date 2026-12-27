"""Checks, and the policies that say when they run (docs/decisions/0050-guardrail-groups-and-policies-v1.md).

The gateway does the checking, in internal/guardrails/check.go. Here we make sure that it understands every check.
"""

import re
from collections.abc import Sequence
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from control_plane.domain.route_rules import LABEL_NAME, LabelName

CheckKind = Literal[
    "personal_data",
    "secrets",
    "words",
    "topics",
    "hidden_instructions",
    "sql",
    "code",
    "links",
    "length",
    "labels",
    "harmful",  # a moderation model decides
    "web",  # a web service of the company decides
]
Action = Literal["refuse", "hide", "note"]
Place = Literal["question", "answer", "before_tool", "after_tool", "passage"]
Covers = Literal["own", "all", "chosen"]
Subject = Literal["application", "environment", "label", "person", "model", "route"]
LimitSubject = Literal[Subject, "provider"]  # a policy looks before anybody knows which provider account is asked

Value = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Pattern = Annotated[str, StringConstraints(min_length=1, max_length=300)]

# The others are about a text as a whole, and no part of it could be taken out.
CAN_HIDE = {"personal_data", "secrets", "words", "links"}
NEEDS_VALUES = {"topics", "labels"}
HAS_VALUES = NEEDS_VALUES | {"personal_data", "words", "links", "harmful"}
# Which kind of model does the check. Both are in the list of models, with their approval, their price and their key.
ASKS = {"harmful": "moderation", "web": "service"}
PERSONAL_DATA = {"phone", "email", "aadhaar", "pan"}
WEBSITE = re.compile(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}")

# What Python reads and Go does not: looking ahead and behind, going back to an earlier part, and the like. With them a
# pattern could need hours for one text, so Go left them out.
NOT_IN_GO = re.compile(r"\(\?(?:[=!>(#]|<[=!]|P[=>])|[*+?]\+")
ESCAPES_NOT_IN_GO = re.compile(r"\\[1-9Z]")
ESCAPE_OR_SET = re.compile(r"\\.|\[[^\]]*\]")  # in these, a plus is only a plus
LONGEST_REPEAT = 1000  # Go allows no more in "{…}"


class GuardrailCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: CheckKind
    when_found: Action = "refuse"
    if_it_fails: Literal["refuse", "pass"] = "refuse"  # when the check itself cannot work
    values: Annotated[list[Value], Field(max_length=200)] = []  # topics, words, allowed websites, labels, or kinds
    patterns: Annotated[list[Pattern], Field(max_length=20)] = []  # only for words
    longest: Annotated[int, Field(ge=0, le=10_000_000)] = 0  # letters, only for the length
    model_id: UUID | None = None  # whom to ask, for "harmful" and "web"

    @field_validator("patterns")
    @classmethod
    def can_be_read_by_go(cls, patterns: list[str]) -> list[str]:
        for pattern in patterns:
            check_pattern(pattern)
        return patterns

    @model_validator(mode="after")
    def has_what_it_needs(self) -> Self:
        if self.when_found == "hide" and self.kind not in CAN_HIDE:
            raise ValueError("This check looks at a text as a whole. It can refuse or note it, but not hide a part.")
        if self.values and self.kind not in HAS_VALUES:
            raise ValueError("This check needs no list.")
        if not self.values and self.kind in NEEDS_VALUES:
            raise ValueError("This check needs a list of what it looks for.")
        if self.patterns and self.kind != "words":
            raise ValueError("Only the check for words can have patterns.")
        if self.kind == "words" and not self.values and not self.patterns:
            raise ValueError("Write at least one word or one pattern.")
        if (self.kind == "length") != (self.longest > 0):
            raise ValueError("Say how many letters are allowed if the check is about the length, and only then.")
        if (self.kind in ASKS) != (self.model_id is not None):
            raise ValueError("Choose who does the check if a model or a web service does it, and only then.")
        if self.kind == "personal_data" and not set(self.values) <= PERSONAL_DATA:
            raise ValueError(f"The kinds of personal data are {', '.join(sorted(PERSONAL_DATA))}.")
        if self.kind == "links" and not all(WEBSITE.fullmatch(website.lower()) for website in self.values):
            raise ValueError('Write websites without "https://" and without a page: tomato.example.')
        if self.kind == "labels" and not all(re.fullmatch(LABEL_NAME, label) for label in self.values):
            raise ValueError("A label has small letters, digits, dots and dashes.")
        return self


def check_pattern(pattern: str) -> None:
    escapes = ESCAPES_NOT_IN_GO.search(pattern.replace(r"\\", ""))
    if escapes or NOT_IN_GO.search(ESCAPE_OR_SET.sub("x", pattern)):
        raise ValueError(f"Looking ahead or behind and going back to an earlier part are not possible: {pattern}")
    if any(int(count) > LONGEST_REPEAT for count in re.findall(r"\{(?:\d*,)?(\d+)", pattern)):
        raise ValueError(f"A part can be repeated {LONGEST_REPEAT} times at most: {pattern}")
    try:
        re.compile(re.sub(r"\\[pP](?:\{\^?\w+\}|[A-Z])", r"\\w", pattern))  # Go knows \p{Devanagari}, Python does not
    except re.error as problem:
        raise ValueError(f"This is no pattern: {pattern} ({problem.msg})") from problem


class LimitCondition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    about: LimitSubject
    label: LabelName | Literal[""] = ""
    values: Annotated[list[Value], Field(min_length=1, max_length=50)]  # a person is named by their id

    @model_validator(mode="after")
    def names_its_label(self) -> Self:
        if (self.about == "label") != bool(self.label):
            raise ValueError("Name the label if the condition is about one, and only then.")
        return self


class PolicyCondition(LimitCondition):
    about: Subject


Conditions = Annotated[list[PolicyCondition], Field(max_length=10)]
LimitConditions = Annotated[list[LimitCondition], Field(max_length=10)]


def to_store(models: Sequence[GuardrailCheck] | Sequence[LimitCondition]) -> list[dict[str, Any]]:
    return [model.model_dump(mode="json") for model in models]
