"""Unit tests for central environment configuration."""

from __future__ import annotations

import pytest

from app.config import Settings, get_settings


def _clear_credential_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove application environment variables for isolated tests."""
    for key in (
        "OPENAI_API_KEY",
        "OPENAI_MODEL",
        "ADZUNA_APP_ID",
        "ADZUNA_APP_KEY",
        "ADZUNA_COUNTRY",
    ):
        monkeypatch.delenv(key, raising=False)


def test_defaults_without_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing credentials must not raise and Adzuna country must default to 'in'."""
    _clear_credential_env(monkeypatch)
    settings = Settings(_env_file=None)

    assert settings.adzuna_country == "in"
    assert settings.openai_model == "gpt-4o-mini"
    assert settings.openai_api_key is None
    assert settings.adzuna_app_id is None
    assert settings.adzuna_app_key is None
    assert not settings.is_openai_configured
    assert not settings.is_adzuna_configured
    assert not settings.is_fully_configured
    assert settings.get_missing_credentials() == [
        "OPENAI_API_KEY",
        "ADZUNA_APP_ID",
        "ADZUNA_APP_KEY",
    ]


def test_placeholder_and_blank_values_treated_as_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Template placeholders or blank strings must not be treated as valid credentials."""
    _clear_credential_env(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "your_openai_api_key_here")
    monkeypatch.setenv("ADZUNA_APP_ID", "   ")
    monkeypatch.setenv("ADZUNA_APP_KEY", "your_adzuna_app_key_here")
    monkeypatch.setenv("ADZUNA_COUNTRY", "  ")

    settings = Settings(_env_file=None)

    assert settings.adzuna_country == "in"
    assert not settings.is_openai_configured
    assert not settings.is_adzuna_configured
    assert settings.get_credential_summary() == {
        "openai": False,
        "adzuna": False,
        "all": False,
    }


def test_configured_credentials_and_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """Valid environment variables should populate settings and mask secret values."""
    _clear_credential_env(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-12345")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o")
    monkeypatch.setenv("ADZUNA_APP_ID", "app-id-99")
    monkeypatch.setenv("ADZUNA_APP_KEY", "app-key-99")
    monkeypatch.setenv("ADZUNA_COUNTRY", "GB")

    settings = get_settings()

    assert settings.is_openai_configured
    assert settings.is_adzuna_configured
    assert settings.is_fully_configured
    assert settings.get_missing_credentials() == []
    assert settings.openai_model == "gpt-4o"
    assert settings.adzuna_country == "gb"
    assert "sk-test-12345" not in repr(settings)
    assert "app-key-99" not in repr(settings)
