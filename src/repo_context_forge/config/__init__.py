"""Validated application configuration loaded from YAML."""

import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class ConfigurationError(Exception):
    """Raised when configuration cannot be read or validated."""


class WorkspaceConfig(BaseModel):
    """Configuration for one named local workspace."""

    model_config = ConfigDict(extra="forbid")
    path: Path


class AppConfig(BaseModel):
    """Application-level settings."""

    model_config = ConfigDict(extra="forbid")
    log_level: str = "INFO"

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("log_level must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
        return normalized


class SecurityConfig(BaseModel):
    """Security defaults for repository access."""

    model_config = ConfigDict(extra="forbid")
    denied_patterns: list[str] = Field(
        default_factory=lambda: [
            ".env",
            ".env.*",
            "*.pem",
            "*.key",
            "**/.git/**",
            "**/node_modules/**",
            "**/.venv/**",
            "**/__pycache__/**",
        ]
    )
    max_file_size_bytes: int = Field(default=1_000_000, gt=0)
    max_tree_entries: int = Field(default=2_000, gt=0)
    default_tree_depth: int = Field(default=4, gt=0)


class ContextConfig(BaseModel):
    """Bounds and output location for deterministic context packs."""

    model_config = ConfigDict(extra="forbid")
    output_root: Path = Path(".context-output")
    max_files_per_pack: int = Field(default=5_000, gt=0)
    max_symbols_per_pack: int = Field(default=10_000, gt=0)
    max_source_references_per_section: int = Field(default=200, gt=0)
    max_markdown_chars_per_file: int = Field(default=100_000, gt=0)
    include_git_history: bool = True
    recent_commit_limit: int = Field(default=20, gt=0)


class Settings(BaseModel):
    """Complete application settings."""

    model_config = ConfigDict(extra="forbid")
    app: AppConfig = Field(default_factory=AppConfig)
    workspaces: dict[str, WorkspaceConfig] = Field(default_factory=dict)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    context: ContextConfig = Field(default_factory=ContextConfig)

    @field_validator("workspaces")
    @classmethod
    def validate_workspace_names(
        cls, value: dict[str, WorkspaceConfig]
    ) -> dict[str, WorkspaceConfig]:
        pattern = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
        for name in value:
            if not pattern.fullmatch(name):
                raise ValueError("workspace names must match ^[A-Za-z0-9][A-Za-z0-9._-]*$")
        return value


def load_config(path: Path | None) -> Settings:
    """Load and validate YAML configuration, or return safe defaults."""
    if path is None:
        return Settings()
    try:
        with path.open(encoding="utf-8") as config_file:
            raw: Any = yaml.safe_load(config_file)
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise ConfigurationError("configuration root must be a YAML mapping")
        return Settings.model_validate(raw)
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise ConfigurationError(f"invalid configuration: {exc}") from exc
