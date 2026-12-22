"""What can be chosen when the control plane starts."""

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Each field is read from the environment: "port" comes from CONTROL_PLANE_PORT."""

    model_config = SettingsConfigDict(
        env_prefix="CONTROL_PLANE_",
        # An error about a wrong setting would otherwise print its value, and that can be a password.
        hide_input_in_errors=True,
    )

    # 127.0.0.1 can be reached only from this computer.
    host: str = "127.0.0.1"

    # The console's API.
    port: int = 8000

    # For our own services and monitoring. Never published (docs/decisions/0028-test-hooks-v1.md).
    internal_port: int = 8001

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
