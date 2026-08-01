"""Configuration loading and environment settings."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from audition_watcher.schemas import CriteriaConfig, SourcesConfig


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    database_url: str = Field(
        default="sqlite:///data/audition_watcher.db",
        alias="DATABASE_URL",
    )
    slack_webhook_url: str | None = Field(default=None, alias="SLACK_WEBHOOK_URL")
    resend_api_key: str | None = Field(default=None, alias="RESEND_API_KEY")
    notification_email_from: str | None = Field(default=None, alias="NOTIFICATION_EMAIL_FROM")
    notification_email_to: str | None = Field(default=None, alias="NOTIFICATION_EMAIL_TO")
    notification_providers: str = Field(default="email", alias="NOTIFICATION_PROVIDERS")

    def provider_names(self) -> list[str]:
        return [p.strip() for p in self.notification_providers.split(",") if p.strip()]


def load_yaml(path: Path) -> dict:
    if not path.exists():
        msg = f"Config file not found: {path}"
        raise FileNotFoundError(msg)
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        msg = f"Config file must contain a mapping: {path}"
        raise ValueError(msg)
    return data


def load_criteria(path: Path | None = None) -> CriteriaConfig:
    config_path = path or project_root() / "config" / "criteria.yaml"
    return CriteriaConfig.model_validate(load_yaml(config_path))


def load_sources(path: Path | None = None) -> SourcesConfig:
    config_path = path or project_root() / "config" / "sources.yaml"
    return SourcesConfig.model_validate(load_yaml(config_path))


def validate_all_config(
    criteria_path: Path | None = None,
    sources_path: Path | None = None,
) -> tuple[CriteriaConfig, SourcesConfig]:
    criteria = load_criteria(criteria_path)
    sources = load_sources(sources_path)
    return criteria, sources
