"""What can be chosen when the agent runtime starts."""

from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Each field is read from the environment: "port" comes from AGENT_RUNTIME_PORT."""

    model_config = SettingsConfigDict(env_prefix="AGENT_RUNTIME_", hide_input_in_errors=True)

    host: str = "127.0.0.1"
    port: int = 8200
    behind_proxy: bool = False  # every call comes through our own proxy, so its header with the address can be trusted
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    database_host: str = "127.0.0.1"
    database_port: int = 5433
    database_name: str = "tomato"
    database_password: SecretStr = Field(validation_alias="AGENT_RUNTIME_DB_PASSWORD", min_length=1)

    # What the gateway proves itself with.
    gateway_token: SecretStr = Field(validation_alias="TOMATO_GATEWAY_TOKEN", min_length=1)

    embedder_address: str = "http://127.0.0.1:8300"

    # What we prove ourselves with at the control plane. Conversations are encrypted with it too. Without it, no agent
    # runs.
    token: SecretStr = Field(default=SecretStr(""), validation_alias="TOMATO_AGENT_RUNTIME_TOKEN")
    control_plane_address: str = "http://127.0.0.1:8001"
    gateway_address: str = "http://127.0.0.1:8090"
    tool_gateway_address: str = "http://127.0.0.1:8100"
    workers: int = 16  # agents that work at the same moment. Most of the time they wait for a model

    # Documents that are read at the same moment. Each may need 768 MB.
    readers: int = 1
