"""Well known servers with tools (catalog/known_tool_servers.toml)."""

import tomllib
from typing import Literal

from pydantic import BaseModel, ConfigDict, TypeAdapter


class KnownServer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    about: str
    url: str
    sign_in: Literal["none", "key", "person"]  # "person": everybody signs in there with their own account
    page: str  # where its maker describes it


def parse_known_servers(text: str) -> list[KnownServer]:
    return TypeAdapter(list[KnownServer]).validate_python(tomllib.loads(text)["servers"])
