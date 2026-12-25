"""What can be chosen when the agent runtime starts."""

from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Each field is read from the environment: "port" comes from AGENT_RUNTIME_PORT."""

    model_config = SettingsConfigDict(env_prefix="AGENT_RUNTIME_", hide_input_in_errors=True)

    host: str = "127.0.0.1"
    port: int = 8200
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    database_host: str = "127.0.0.1"
    database_port: int = 5433
    database_name: str = "tomato"
    database_password: SecretStr = Field(validation_alias="AGENT_RUNTIME_DB_PASSWORD", min_length=1)

    # What the gateway proves itself with.
    gateway_token: SecretStr = Field(validation_alias="TOMATO_GATEWAY_TOKEN", min_length=1)

    embedder_address: str = "http://127.0.0.1:8300"

    # Documents that are read at the same moment. Each may need 768 MB.
    readers: int = 1
