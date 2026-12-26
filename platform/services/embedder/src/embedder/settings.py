"""What can be chosen when the embedder starts."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Each field is read from the environment: "port" comes from EMBEDDER_PORT."""

    model_config = SettingsConfigDict(env_prefix="EMBEDDER_")

    host: str = "127.0.0.1"
    port: int = 8300
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # The files of the two models. The Dockerfile puts them there.
    model_folder: Path = Path("/model")
    judge_folder: Path = Path("/judge")

    # Processor cores for one text. More than two make a short question hardly faster.
    threads: int = 2

    # Texts at the same moment. The others wait. Two at once would share the same cores, and both take longer.
    at_once: int = 1
