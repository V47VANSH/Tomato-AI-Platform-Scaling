"""What can be chosen when the eval runner starts."""

from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Each field is read from the environment: "port" comes from EVAL_RUNNER_PORT."""

    model_config = SettingsConfigDict(env_prefix="EVAL_RUNNER_", hide_input_in_errors=True)

    host: str = "127.0.0.1"
    port: int = 8400  # only for the health check and the metrics
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    database_host: str = "127.0.0.1"
    database_port: int = 5433
    database_name: str = "tomato"
    database_password: SecretStr = Field(validation_alias="EVAL_RUNNER_DB_PASSWORD", min_length=1)

    # What we prove ourselves with at the control plane, which gives us a pass for each comparison.
    token: SecretStr = Field(validation_alias="TOMATO_EVAL_RUNNER_TOKEN", min_length=1)
    control_plane_address: str = "http://127.0.0.1:8001"
    gateway_address: str = "http://127.0.0.1:8090"

    runs_at_once: int = 4
