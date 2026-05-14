"""Configuration: TOML + env-var overrides, via PydanticSettings."""
from __future__ import annotations

import os
import secrets
import tomllib
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "tokenwatch" / "config.toml"


class ServerConfig(BaseModel):
    bind: str = "127.0.0.1"
    port: int = 8787
    bearer_token: str = Field(default_factory=lambda: secrets.token_urlsafe(32))


class ClaudeCodeProviderConfig(BaseModel):
    enabled: bool = True
    claude_dir: Path = Field(default_factory=lambda: Path.home() / ".claude")
    plan_tier_override_tokens: int = 0


class ProvidersConfig(BaseModel):
    claude_code: ClaudeCodeProviderConfig = Field(
        default_factory=ClaudeCodeProviderConfig,
        alias="claude-code",
    )

    model_config = {"populate_by_name": True}


class AlertsConfig(BaseModel):
    """Alert thresholds. Read by the phone companion via the /usage poll
    response shape decisions; the daemon itself does not fire alerts in v1
    (alert logic lives in PebbleKit JS — see design spec §9)."""

    thresholds_pct: list[int] = Field(default_factory=lambda: [50, 80, 95])
    burn_rate_spike_multiplier: float = 2.0


class Config(BaseSettings):
    server: ServerConfig = Field(default_factory=ServerConfig)
    providers: ProvidersConfig = Field(default_factory=ProvidersConfig)
    alerts: AlertsConfig = Field(default_factory=AlertsConfig)

    model_config = SettingsConfigDict(
        env_prefix="TOKENWATCH_",
        env_nested_delimiter="__",
        extra="ignore",
    )


def _resolve_path() -> Path:
    env = os.environ.get("TOKENWATCH_CONFIG")
    return Path(env) if env else DEFAULT_CONFIG_PATH


def load_config() -> Config:
    path = _resolve_path()
    file_data: dict = {}
    if path.is_file():
        with path.open("rb") as fh:
            file_data = tomllib.load(fh)
    # `[providers.claude-code]` TOML keys come through with a dash — translate.
    if "providers" in file_data and "claude-code" in file_data["providers"]:
        file_data["providers"]["claude_code"] = file_data["providers"].pop("claude-code")
    cfg = Config.model_validate(file_data)
    # Env var override for the bearer token (single most security-sensitive value).
    env_token = os.environ.get("TOKENWATCH_BEARER_TOKEN")
    if env_token:
        cfg = cfg.model_copy(update={"server": cfg.server.model_copy(update={"bearer_token": env_token})})
    return cfg
