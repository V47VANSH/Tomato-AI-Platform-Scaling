"""What a team's guardrails can be set to."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Topic = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Topics = Annotated[list[Topic], Field(max_length=20)]


class Guardrails(BaseModel):
    pii_mode: Literal["redact", "block"] = "redact"  # personal data is hidden, or the request is refused. No "off"
    blocked_topics: Topics = []
    schema_repair: bool = True  # an answer in the wrong format is asked for once more
