"""Runtime settings, read from `KINRECALL_*` environment variables.

Relative paths are resolved against the backend or repo directory so the
app behaves the same from any working directory.
"""

from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """App configuration with `KINRECALL_` prefixed environment overrides.

    Attributes:
        database_path: SQLite file path; relative paths resolve under `backend/`.
        extraction_adapter: Document adapter choice; `auto` picks Fireworks only
            when an API key is set.
        fireworks_api_key: Fireworks API key, or None for the offline fixture.
        fireworks_model: Fireworks model slug used by the extractor and comparator.
        fireworks_reasoning_effort: Optional reasoning effort for the model call.
        fireworks_prompt_variant: Prompt layout for the model comparator.
        fireworks_input_usd_per_mtok: Optional published input price per million tokens.
        fireworks_output_usd_per_mtok: Optional published output price per million tokens.
        eval_report_path: Where the comparison runner writes its report JSON.
    """

    model_config = SettingsConfigDict(env_prefix="KINRECALL_")

    database_path: Path = Path("data/kinrecall.db")
    #: `auto` uses Fireworks only when an API key is set.
    extraction_adapter: Literal["auto", "fixture", "fireworks"] = "auto"
    fireworks_api_key: str | None = None
    fireworks_model: str = "accounts/fireworks/models/inkling-2-mini"
    #: Optional reasoning effort sent to the single model call comparator.
    fireworks_reasoning_effort: str | None = "low"
    #: Prompt layout for the single model call comparator, chosen on dev.
    fireworks_prompt_variant: Literal["control", "grouped"] = "grouped"
    #: Optional published Fireworks prices, so the eval can report cost. Unset
    #: means cost is marked unavailable rather than guessed.
    fireworks_input_usd_per_mtok: float | None = None
    fireworks_output_usd_per_mtok: float | None = None
    eval_report_path: Path = Path("docs/eval-report.json")
    #: Origins the frontend may come from. Anything else is refused by CORS.
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    @model_validator(mode="after")
    def fireworks_adapter_needs_a_key(self) -> "Settings":
        """A live adapter without a key fails at startup, not per request."""
        if self.extraction_adapter == "fireworks" and not self.fireworks_api_key:
            raise ValueError(
                "extraction_adapter=fireworks needs KINRECALL_FIREWORKS_API_KEY"
            )
        return self

    @field_validator("database_path")
    @classmethod
    def resolve_database_path(cls, value: Path) -> Path:
        """Resolve a relative database path against the backend directory.

        Args:
            value: Configured database path.

        Returns:
            An absolute path, unchanged when already absolute.
        """
        if value.is_absolute():
            return value
        return (BACKEND_DIR / value).resolve()

    @field_validator("eval_report_path")
    @classmethod
    def resolve_eval_report_path(cls, value: Path) -> Path:
        """Resolve a relative report path against the repository root.

        Args:
            value: Configured eval report path.

        Returns:
            An absolute path, unchanged when already absolute.
        """
        if value.is_absolute():
            return value
        return (REPO_DIR / value).resolve()
