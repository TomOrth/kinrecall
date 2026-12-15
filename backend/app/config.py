from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KINRECALL_")

    database_path: Path = Path("data/kinrecall.db")
    #: `auto` uses Fireworks only when an API key is set.
    extraction_adapter: Literal["auto", "fixture", "fireworks"] = "auto"
    fireworks_api_key: str | None = None
    fireworks_model: str = "accounts/fireworks/models/gpt-oss-120b"

    @field_validator("database_path")
    @classmethod
    def resolve_database_path(cls, value: Path) -> Path:
        if value.is_absolute():
            return value
        return (BACKEND_DIR / value).resolve()
