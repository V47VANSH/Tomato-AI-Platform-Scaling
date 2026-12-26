"""What can be chosen when the control plane starts."""

from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from control_plane.domain.passes import PassKeys
from control_plane.domain.sealing import read_key


def read_parts(text: str) -> dict[str, str]:
    """ "a=http://a/ready,b=http://b/ready"  ->  the name of each part and its address."""
    parts = dict(pair.strip().partition("=")[::2] for pair in text.split(",") if pair.strip())
    if not all(name and address.startswith("http") for name, address in parts.items()):
        raise ValueError("TOMATO_PARTS needs the form name=http://address,name=http://address")
    return parts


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

    # The main database, as compose.yaml starts it.
    database_host: str = "127.0.0.1"
    database_port: int = 5433
    database_name: str = "tomato"

    # The database with the traces. A slow report there cannot disturb the main one.
    telemetry_database_host: str = "127.0.0.1"
    telemetry_database_port: int = 5433
    telemetry_database_name: str = "tomato_telemetry"

    # Without a default, so a missing password stops the start and not the first request. SecretStr prints as stars.
    # The names have no prefix, because the command that creates the database users reads the same variables.
    control_app_password: SecretStr = Field(validation_alias="CONTROL_APP_DB_PASSWORD", min_length=1)
    control_platform_password: SecretStr = Field(validation_alias="CONTROL_PLATFORM_DB_PASSWORD", min_length=1)
    control_snapshot_password: SecretStr = Field(validation_alias="CONTROL_SNAPSHOT_DB_PASSWORD", min_length=1)

    # The evaluators' test hook: teams without a login. Off, unless the deployment is there to be tested.
    eval_hooks: bool = Field(default=False, validation_alias="TOMATO_EVAL_HOOKS")
    eval_route: str = Field(default="default", validation_alias="TOMATO_EVAL_ROUTE")  # "test": pretend providers
    eval_teams_per_minute: int = 60  # from one address
    eval_teams_per_day: int = 300  # from one address
    eval_teams_per_day_in_total: int = 1000
    eval_default_rpm: int = 600  # high enough for a load test
    eval_default_budget_inr: int = 100

    # What the gateway proves itself with. The gateway reads the same variable.
    gateway_token: SecretStr = Field(validation_alias="TOMATO_GATEWAY_TOKEN", min_length=1)

    # What the agent runtime proves itself with. Conversations with agents are encrypted with it too. Without one, no
    # agent runs, and everything else works.
    agent_runtime_token: SecretStr = Field(default=SecretStr(""), validation_alias="TOMATO_AGENT_RUNTIME_TOKEN")

    # What the eval runner proves itself with. Without one, comparisons wait for ever, and everything else works.
    eval_runner_token: SecretStr = Field(default=SecretStr(""), validation_alias="TOMATO_EVAL_RUNNER_TOKEN")

    # What the support chat proves itself with. Only the command that prepares the chat reads it here.
    support_key: SecretStr = Field(default=SecretStr(""), validation_alias="TOMATO_SUPPORT_KEY")

    # The gateway for tools, which looks at tool servers for us. The same token as above opens it.
    tool_gateway_address: str = Field(default="http://127.0.0.1:8100", validation_alias="TOMATO_TOOL_GATEWAY")

    # The console as browsers reach it. Tool servers send people back there after they have signed in.
    console_address: str = Field(default="http://localhost:3000", validation_alias="TOMATO_CONSOLE_URL")

    # Where gateways hear that settings have changed. Secret, because an address can hold a password.
    redis_url: SecretStr = Field(default=SecretStr("redis://127.0.0.1:6380/0"), validation_alias="REDIS_LIMITS_URL")

    # Seals the copy of the settings in Redis and the keys of provider accounts. The gateway opens both with this key.
    encryption_key: SecretStr = Field(validation_alias="TOMATO_ENCRYPTION_KEY")

    # Signs the passes for the playground. Without it nobody gets one.
    pass_signing_key: SecretStr = Field(default=SecretStr(""), validation_alias="TOMATO_PASS_SIGNING_KEY")

    # Custom models on this computer and in its network, also without https. Only for development.
    allow_private_urls: bool = Field(default=False, validation_alias="TOMATO_ALLOW_PRIVATE_URLS")

    # The other parts of the platform, for the page that shows how they are: "gateway-1=http://gateway-1:8090/ready,…".
    parts: str = Field(default="", validation_alias="TOMATO_PARTS")

    # Who may sign in to the console (docs/decisions/0014). Without these nobody can, and everything else works.
    login_address: str = Field(default="", validation_alias="SUPABASE_URL")
    login_secret_key: SecretStr = Field(default=SecretStr(""), validation_alias="SUPABASE_SECRET_KEY")
    first_admin_email: str = Field(default="", validation_alias="TOMATO_FIRST_ADMIN_EMAIL")
    # The accounts behind the buttons for visitors on the sign-in page. Only their password is not here.
    visitor_emails: str = Field(default="", validation_alias="TOMATO_VISITOR_EMAILS")  # with a comma between them

    @field_validator("login_address")
    @classmethod
    def without_a_slash_at_the_end(cls, value: str) -> str:
        return value.rstrip("/")  # it is also part of the name of who made a token, and that must fit exactly

    @field_validator("parts")
    @classmethod
    def check_parts(cls, value: str) -> str:
        read_parts(value)
        return value

    @field_validator("encryption_key")
    @classmethod
    def check_encryption_key(cls, value: SecretStr) -> SecretStr:
        read_key(value.get_secret_value())  # a wrong one stops the start, and not the first change of a setting
        return value

    @field_validator("pass_signing_key")
    @classmethod
    def check_pass_signing_key(cls, value: SecretStr) -> SecretStr:
        PassKeys(value.get_secret_value())
        return value
