"""What can be chosen when the pretend login service starts."""

from datetime import timedelta

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Each field is read from the environment: "port" comes from MOCK_LOGIN_PORT."""

    model_config = SettingsConfigDict(env_prefix="MOCK_LOGIN_", hide_input_in_errors=True)

    host: str = "127.0.0.1"
    port: int = 8901

    # How others reach it. It stands in every token as its maker, and the control plane compares it.
    address: str = Field(default="http://127.0.0.1:8901", validation_alias="SUPABASE_URL")
    publishable_key: str = Field(default="pretend-publishable", validation_alias="SUPABASE_PUBLISHABLE_KEY")
    secret_key: SecretStr = Field(default=SecretStr("pretend-secret"), validation_alias="SUPABASE_SECRET_KEY")

    # The one account that is there from the start. The control plane makes it the first admin.
    first_email: str = Field(default="", validation_alias="TOMATO_FIRST_ADMIN_EMAIL")
    first_password: SecretStr = SecretStr("")

    token_lifetime: timedelta = timedelta(hours=1)
    sign_up_open: bool = False  # true shows what the control plane does with a badly set up project
