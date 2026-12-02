from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class CaptchaConfig(BaseModel):
    url_patterns: list[str] = Field(default_factory=list)
    title_patterns: list[str] = Field(default_factory=list)
    selectors: list[str] = Field(default_factory=list)


class AppConfig(BaseModel):
    idle_close_minutes: int = 10
    nav_timeout_ms: int = 45000
    total_timeout_ms: int = 60000
    queue_wait_ms: int = 30000
    max_concurrent_profiles: int = 2
    max_html_bytes: int = 5_000_000
    screenshot_quality: int = 60
    allowed_hosts: list[str] = Field(
        default_factory=lambda: ["127.0.0.1", "localhost", "::1"]
    )
    log_max_bytes: int = 10_485_760
    log_backups: int = 5
    log_dir: str = "logs"
    captcha: CaptchaConfig = Field(default_factory=CaptchaConfig)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bridge_api_key: str = Field(default="change-me", alias="BRIDGE_API_KEY")
    bridge_host: str = Field(default="127.0.0.1", alias="BRIDGE_HOST")
    bridge_port: int = Field(default=8787, alias="BRIDGE_PORT")
    bridge_config: str = Field(default="config.yaml", alias="BRIDGE_CONFIG")


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Config inválida em {path}: esperado mapping")
    return data


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_app_config() -> AppConfig:
    settings = get_settings()
    path = Path(os.environ.get("BRIDGE_CONFIG", settings.bridge_config))
    if not path.is_file():
        example = Path("config.example.yaml")
        path = example if example.is_file() else path
    return AppConfig.model_validate(_load_yaml(path))


def clear_config_caches() -> None:
    get_settings.cache_clear()
    get_app_config.cache_clear()