"""Validated application configuration loaded from YAML."""

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)

_MODEL_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_MCP_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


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


class ModelProviderConfig(BaseModel):
    """Network-free configuration for one local model provider."""

    model_config = ConfigDict(extra="forbid")
    provider: str
    model: str = Field(min_length=1, max_length=200)
    base_url: str
    api_key: SecretStr | None = Field(default=None, exclude=True, repr=False)
    enabled: bool = True
    tool_calling: bool = False
    context_window: int = Field(default=32_768, gt=0)
    request_timeout_seconds: float = Field(default=120.0, gt=0, le=600.0)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=2_048, gt=0)

    @field_validator("provider")
    @classmethod
    def validate_provider(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized != "ollama":
            raise ValueError("provider must be ollama")
        return normalized

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("base_url must be an HTTP or HTTPS URL")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("base_url must not contain credentials")
        if parsed.query or parsed.fragment:
            raise ValueError("base_url must not contain a query or fragment")
        return value.rstrip("/")


class ModelsConfig(BaseModel):
    """Named local model definitions and optional default selection."""

    model_config = ConfigDict(extra="forbid")
    default: str | None = None
    providers: dict[str, ModelProviderConfig] = Field(default_factory=dict)

    @field_validator("providers")
    @classmethod
    def validate_model_names(
        cls, value: dict[str, ModelProviderConfig]
    ) -> dict[str, ModelProviderConfig]:
        for name in value:
            if not _MODEL_NAME_PATTERN.fullmatch(name):
                raise ValueError("model names must match ^[A-Za-z0-9][A-Za-z0-9._-]*$")
        return value

    @model_validator(mode="after")
    def validate_default_model(self) -> "ModelsConfig":
        if self.default is None:
            return self
        if not _MODEL_NAME_PATTERN.fullmatch(self.default):
            raise ValueError("default model name is invalid")
        configured = self.providers.get(self.default)
        if configured is None:
            raise ValueError("default model must exist")
        if not configured.enabled:
            raise ValueError("default model must be enabled")
        return self


class LLMConfig(BaseModel):
    """Global bounds applied to local model requests and responses."""

    model_config = ConfigDict(extra="forbid")
    max_request_messages: int = Field(default=100, gt=0)
    max_tool_definitions: int = Field(default=100, gt=0)
    max_tool_schema_chars: int = Field(default=100_000, gt=0)
    max_response_chars: int = Field(default=100_000, gt=0)


class MCPServerConfig(BaseModel):
    """Trusted local configuration for one stdio MCP server."""

    model_config = ConfigDict(extra="forbid")
    transport: str = "stdio"
    command: str = Field(min_length=1, max_length=500)
    args: list[str] = Field(default_factory=list, max_length=100)
    enabled: bool = True
    namespace: str
    allowed_tools: list[str] = Field(default_factory=lambda: ["*"])
    env: dict[str, str] = Field(default_factory=dict)

    @field_validator("transport")
    @classmethod
    def validate_transport(cls, value: str) -> str:
        if value != "stdio":
            raise ValueError("MCP transport must be stdio")
        return value

    @field_validator("command")
    @classmethod
    def validate_command(cls, value: str) -> str:
        if not value.strip() or "\x00" in value or "\n" in value or "\r" in value:
            raise ValueError("MCP command must be one non-empty executable argument")
        return value

    @field_validator("args")
    @classmethod
    def validate_args(cls, value: list[str]) -> list[str]:
        if any("\x00" in item or "\n" in item or "\r" in item for item in value):
            raise ValueError("MCP arguments must not contain control separators")
        return value

    @field_validator("namespace")
    @classmethod
    def validate_namespace(cls, value: str) -> str:
        if not _MCP_NAME_PATTERN.fullmatch(value) or "__" in value:
            raise ValueError("MCP namespace must be a conservative identifier without '__'")
        return value

    @field_validator("allowed_tools")
    @classmethod
    def validate_allowed_tools(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError("allowed_tools must contain at least one pattern")
        for pattern in value:
            if not re.fullmatch(r"[A-Za-z0-9_*?-]+", pattern):
                raise ValueError("allowed_tools entries must be conservative glob patterns")
        return value

    @field_validator("env")
    @classmethod
    def validate_environment(cls, value: dict[str, str]) -> dict[str, str]:
        environment_name = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
        if any(not environment_name.fullmatch(name) for name in value):
            raise ValueError("MCP environment variable names are invalid")
        if any("\x00" in item for item in value.values()):
            raise ValueError("MCP environment values must not contain null bytes")
        return value


class MCPConfig(BaseModel):
    """Bounds and named local stdio servers for the MCP client runtime."""

    model_config = ConfigDict(extra="forbid")
    default_tool_timeout_seconds: float = Field(default=20.0, gt=0, le=600)
    startup_timeout_seconds: float = Field(default=15.0, gt=0, le=120)
    shutdown_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    max_tool_result_chars: int = Field(default=30_000, gt=0, le=1_000_000)
    max_tools_per_server: int = Field(default=200, gt=0, le=2_000)
    max_total_tools: int = Field(default=500, gt=0, le=5_000)
    max_tool_schema_chars: int = Field(default=100_000, gt=0, le=1_000_000)
    servers: dict[str, MCPServerConfig] = Field(default_factory=dict)

    @field_validator("servers")
    @classmethod
    def validate_servers(cls, value: dict[str, MCPServerConfig]) -> dict[str, MCPServerConfig]:
        namespaces: set[str] = set()
        for name, server in value.items():
            if not _MCP_NAME_PATTERN.fullmatch(name):
                raise ValueError("MCP server names must be conservative identifiers")
            if server.namespace in namespaces:
                raise ValueError("MCP server namespaces must be unique")
            namespaces.add(server.namespace)
        return value


class AgentConfig(BaseModel):
    """Bounds and safety policy for one stateless local agent run."""

    model_config = ConfigDict(extra="forbid")
    default_model: str | None = None
    max_tool_iterations: int = Field(default=8, gt=0, le=50)
    max_tool_calls_per_iteration: int = Field(default=4, gt=0, le=20)
    max_total_tool_calls: int = Field(default=20, gt=0, le=200)
    tool_timeout_seconds: float = Field(default=20.0, gt=0, le=600)
    max_tool_result_chars: int = Field(default=30_000, gt=0, le=1_000_000)
    max_total_tool_result_chars: int = Field(default=120_000, gt=0, le=2_000_000)
    max_user_message_chars: int = Field(default=12_000, gt=0, le=100_000)
    max_answer_chars: int = Field(default=30_000, gt=0, le=200_000)
    max_sources: int = Field(default=100, gt=0, le=1_000)
    max_conversation_messages: int = Field(default=60, gt=1, le=500)
    require_sources_for_repository_claims: bool = True
    allow_parallel_tool_calls: bool = False
    stop_on_tool_error: bool = False
    duplicate_tool_call_limit: int = Field(default=2, gt=0, le=20)

    @field_validator("default_model")
    @classmethod
    def validate_default_model(cls, value: str | None) -> str | None:
        if value is not None and not _MODEL_NAME_PATTERN.fullmatch(value):
            raise ValueError("agent default model name is invalid")
        return value

    @field_validator("allow_parallel_tool_calls")
    @classmethod
    def reject_parallel_tool_calls(cls, value: bool) -> bool:
        if value:
            raise ValueError("parallel agent tool calls are not supported")
        return value

    @model_validator(mode="after")
    def validate_call_bounds(self) -> "AgentConfig":
        if self.max_tool_calls_per_iteration > self.max_total_tool_calls:
            raise ValueError("per-iteration tool-call limit exceeds total tool-call limit")
        if self.max_tool_result_chars > self.max_total_tool_result_chars:
            raise ValueError("individual tool-result limit exceeds cumulative result limit")
        return self


class Settings(BaseModel):
    """Complete application settings."""

    model_config = ConfigDict(extra="forbid")
    app: AppConfig = Field(default_factory=AppConfig)
    workspaces: dict[str, WorkspaceConfig] = Field(default_factory=dict)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    context: ContextConfig = Field(default_factory=ContextConfig)
    models: ModelsConfig = Field(default_factory=ModelsConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    mcp: MCPConfig = Field(default_factory=MCPConfig)
    agent: AgentConfig = Field(default_factory=AgentConfig)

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
