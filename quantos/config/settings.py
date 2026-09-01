"""Validated, environment-based application settings."""

from pydantic import Field, SecretStr, field_validator
from pydantic import ValidationError as PydanticValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.exceptions import SettingsError
from sqlalchemy import URL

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
    db_host: str = Field(default="localhost", min_length=1)
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_name: str = Field(default="quantos", min_length=1)
    db_user: str = Field(default="quantos", min_length=1)
    db_password: SecretStr = Field(default_factory=lambda: SecretStr(""))
    redis_host: str = Field(default="localhost", min_length=1)
    redis_port: int = Field(default=6379, ge=1, le=65535)
    redis_db: int = Field(default=0, ge=0, le=15)

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        """Normalize and validate the configured log level."""
        normalized = value.upper()
        if normalized not in _LOG_LEVELS:
            allowed = ", ".join(sorted(_LOG_LEVELS))
            raise ValueError(f"log_level must be one of: {allowed}")
        return normalized

    @property
    def database_url(self) -> URL:
        """Build a SQLAlchemy URL without exposing it as a plain string."""
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


def load_settings() -> Settings:
    """Load settings and expose configuration failures as QuantOS errors."""
    try:
        return Settings()
    except (OSError, PydanticValidationError, SettingsError) as error:
        raise ConfigurationError("Invalid QuantOS configuration.") from error
