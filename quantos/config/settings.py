"""Validated, environment-based application settings."""

from pydantic import Field, field_validator
from pydantic import ValidationError as PydanticValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.exceptions import SettingsError

from quantos import __version__
from quantos.core.enums import Environment
from quantos.core.exceptions import ConfigurationError

_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


class Settings(BaseSettings):
    """Non-secret settings shared by QuantOS applications."""

    model_config = SettingsConfigDict(
        env_prefix="QUANTOS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = Field(default="quantos-api", min_length=1)
    app_version: str = Field(default=__version__, min_length=1)
    environment: Environment = Field(
        default=Environment.DEVELOPMENT,
        validation_alias="QUANTOS_ENV",
    )
    log_level: str = "INFO"
    debug: bool = False

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        """Normalize and validate the configured log level."""
        normalized = value.upper()
        if normalized not in _LOG_LEVELS:
            allowed = ", ".join(sorted(_LOG_LEVELS))
            raise ValueError(f"log_level must be one of: {allowed}")
        return normalized


def load_settings() -> Settings:
    """Load settings and expose configuration failures as QuantOS errors."""
    try:
        return Settings()
    except (OSError, PydanticValidationError, SettingsError) as error:
        raise ConfigurationError("Invalid QuantOS configuration.") from error
