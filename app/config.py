"""Central environment configuration for Talent Market Scout."""

from __future__ import annotations

from typing import Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_VALUES = frozenset(
    {
        "your_openai_api_key_here",
        "your_adzuna_app_id_here",
        "your_adzuna_app_key_here",
    }
)


def _normalize_optional_credential(value: Any) -> str | None:
    """Return None for empty or template placeholder credential values."""
    if value is None:
        return None
    raw = value.get_secret_value() if isinstance(value, SecretStr) else str(value)
    cleaned = raw.strip()
    if not cleaned or cleaned.lower() in _PLACEHOLDER_VALUES:
        return None
    return cleaned


class Settings(BaseSettings):
    """Application settings loaded safely from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    openai_api_key: SecretStr | None = Field(default=None, alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4o-mini", alias="OPENAI_MODEL")
    adzuna_app_id: str | None = Field(default=None, alias="ADZUNA_APP_ID")
    adzuna_app_key: SecretStr | None = Field(default=None, alias="ADZUNA_APP_KEY")
    adzuna_country: str = Field(default="in", alias="ADZUNA_COUNTRY")

    @field_validator("openai_api_key", "adzuna_app_key", mode="before")
    @classmethod
    def _validate_secret_credential(cls, value: Any) -> SecretStr | None:
        cleaned = _normalize_optional_credential(value)
        return SecretStr(cleaned) if cleaned is not None else None

    @field_validator("adzuna_app_id", mode="before")
    @classmethod
    def _validate_app_id(cls, value: Any) -> str | None:
        return _normalize_optional_credential(value)

    @field_validator("openai_model", mode="before")
    @classmethod
    def _validate_openai_model(cls, value: Any) -> str:
        if value is None:
            return "gpt-4o-mini"
        cleaned = str(value).strip()
        return cleaned or "gpt-4o-mini"

    @field_validator("adzuna_country", mode="before")
    @classmethod
    def _validate_adzuna_country(cls, value: Any) -> str:
        if value is None:
            return "in"
        cleaned = str(value).strip().lower()
        return cleaned or "in"

    @property
    def is_openai_configured(self) -> bool:
        """Return True when a non-empty OpenAI API key is configured."""
        return self.openai_api_key is not None and bool(
            self.openai_api_key.get_secret_value().strip()
        )

    @property
    def is_adzuna_configured(self) -> bool:
        """Return True when both Adzuna app ID and app key are configured."""
        has_id = bool(self.adzuna_app_id and self.adzuna_app_id.strip())
        has_key = self.adzuna_app_key is not None and bool(
            self.adzuna_app_key.get_secret_value().strip()
        )
        return has_id and has_key

    @property
    def is_fully_configured(self) -> bool:
        """Return True when both OpenAI and Adzuna credentials are configured."""
        return self.is_openai_configured and self.is_adzuna_configured

    def get_missing_credentials(self) -> list[str]:
        """Return the environment variable names that still require configuration."""
        missing: list[str] = []
        if not self.is_openai_configured:
            missing.append("OPENAI_API_KEY")
        if not (self.adzuna_app_id and self.adzuna_app_id.strip()):
            missing.append("ADZUNA_APP_ID")
        if not (
            self.adzuna_app_key is not None and bool(self.adzuna_app_key.get_secret_value().strip())
        ):
            missing.append("ADZUNA_APP_KEY")
        return missing

    def get_credential_summary(self) -> dict[str, bool]:
        """Return non-sensitive boolean configuration status by provider."""
        return {
            "openai": self.is_openai_configured,
            "adzuna": self.is_adzuna_configured,
            "all": self.is_fully_configured,
        }


def get_settings() -> Settings:
    """Instantiate and return application settings without raising on missing keys."""
    return Settings()
