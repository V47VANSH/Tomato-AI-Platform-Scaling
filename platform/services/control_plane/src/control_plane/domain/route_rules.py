"""What a route says about one of its models (docs/decisions/0046-rules-of-routes-v1.md).

The same shape is what a person fills in, what the database keeps, and what the gateways get. An empty field means
"as usual" everywhere, so only what somebody has chosen is stored.
"""

import json
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, field_validator, model_validator

LONGEST_SETTINGS = 4000  # letters, as JSON

HeaderName = Annotated[str, StringConstraints(max_length=100, pattern=r"^[A-Za-z0-9-]+$")]
HeaderValue = Annotated[str, StringConstraints(min_length=1, max_length=500, pattern=r"^[ -~]*$")]
LABEL_NAME = r"^[a-z0-9][a-z0-9_.-]{0,39}$"  # the same as in the gateway, internal/api/labels.go
LabelName = Annotated[str, StringConstraints(pattern=LABEL_NAME)]
ConditionValue = Annotated[str, StringConstraints(min_length=1, max_length=100)]

# These say who asks, who pays, or how the request travels. They belong to the provider account and to the gateway.
RESERVED_HEADERS = {
    "accept-encoding",
    "api-key",
    "authorization",
    "connection",
    "cookie",
    "host",
    "openai-organization",
    "openai-project",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "user-agent",
    "x-api-key",
    "x-goog-api-key",
    "x-goog-user-project",
}
RESERVED_HEADER_BEGINNINGS = ("content-", "proxy-", "x-tomato-")

# The question itself, and what the gateway decides or checks. Overwriting these would answer another question.
RESERVED_SETTINGS = {
    "documents",
    "input",
    "messages",
    "model",
    "n",
    "query",
    "response_format",
    "stream",
    "stream_options",
    "tomato",
    "tools",
    "top_n",
}


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    about: Literal["application", "environment", "label"]
    label: LabelName | Literal[""] = ""
    values: Annotated[list[ConditionValue], Field(min_length=1, max_length=20)]

    @model_validator(mode="after")
    def names_its_label(self) -> Self:
        if (self.about == "label") != bool(self.label):
            raise ValueError("Name the label if the condition is about one, and only then.")
        return self


class Rules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tries: Annotated[int, Field(ge=1, le=5)] | None = None  # how often the model is asked before the next one
    pause_ms: Annotated[int, Field(ge=50, le=5000)] | None = None  # between two tries
    first_word_ms: Annotated[int, Field(ge=500, le=60_000)] | None = None  # the longest wait for the first word
    go_on_after: Annotated[list[Annotated[int, Field(ge=400, le=499)]], Field(max_length=20)] = []
    is_never_stand_in: bool = False  # True: the model is only asked if it is the first choice
    settings: Annotated[dict[str, JsonValue], Field(max_length=20)] = {}  # in place of the caller's
    headers: Annotated[dict[HeaderName, HeaderValue], Field(max_length=10)] = {}  # seen by whoever sees the route
    only_for: Annotated[list[Condition], Field(max_length=10)] = []  # all must hold, or the model is left out

    @field_validator("headers")
    @classmethod
    def leaves_our_headers_alone(cls, headers: dict[str, str]) -> dict[str, str]:
        for name in headers:
            if name.lower() in RESERVED_HEADERS or name.lower().startswith(RESERVED_HEADER_BEGINNINGS):
                raise ValueError(f'The header "{name}" cannot be set here. Keys belong to the provider account.')
        return headers

    @field_validator("settings")
    @classmethod
    def leaves_the_question_alone(cls, settings: dict[str, Any]) -> dict[str, Any]:
        for name in settings:
            if name in RESERVED_SETTINGS:
                raise ValueError(f'"{name}" is part of the question and cannot be set here.')
        if "max_completion_tokens" in settings:
            raise ValueError('Write "max_tokens". The gateway uses the name that the model knows.')
        temperature, most = settings.get("temperature", 0), settings.get("max_tokens", 1)
        if isinstance(temperature, bool) or not isinstance(temperature, int | float) or not 0 <= temperature <= 2:
            raise ValueError('"temperature" is a number from 0 to 2.')
        if isinstance(most, bool) or not isinstance(most, int) or most < 1:
            raise ValueError('"max_tokens" is a whole number above 0.')
        if len(json.dumps(settings)) > LONGEST_SETTINGS:
            raise ValueError(f"The settings are longer than {LONGEST_SETTINGS} letters.")
        return settings

    def to_store(self) -> dict[str, Any] | None:
        """Return only what somebody has chosen, or None if that is nothing."""
        return self.model_dump(mode="json", exclude_defaults=True) or None
