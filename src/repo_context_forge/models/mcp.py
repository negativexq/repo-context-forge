"""Project-owned MCP client models."""

from typing import Literal

from pydantic import Field, field_validator

from .repository import ImmutableModel

MCPServerStatus = Literal["configured", "starting", "ready", "failed", "stopped"]
MCPContentType = Literal["text", "json", "resource", "image", "unknown"]


class MCPServerSummary(ImmutableModel):
    name: str
    namespace: str
    transport: Literal["stdio"]
    enabled: bool
    status: MCPServerStatus = "configured"
    tool_count: int = Field(default=0, ge=0)
    error: str | None = None


class MCPToolDefinition(ImmutableModel):
    server_name: str
    namespace: str
    original_name: str
    qualified_name: str
    description: str
    input_schema: dict[str, object]

    @field_validator("input_schema")
    @classmethod
    def validate_object_schema(cls, value: dict[str, object]) -> dict[str, object]:
        if value.get("type") != "object":
            raise ValueError("MCP tool input schema must describe an object")
        return value


class MCPToolCallRequest(ImmutableModel):
    qualified_name: str
    arguments: dict[str, object] = Field(default_factory=dict)


class MCPContentItem(ImmutableModel):
    type: MCPContentType
    text: str | None = None
    data: object | None = None
    mime_type: str | None = None


class MCPToolResult(ImmutableModel):
    qualified_name: str
    server_name: str
    is_error: bool
    content: list[MCPContentItem] = Field(default_factory=list)
    structured_content: object | None = None
    duration_ms: int = Field(ge=0)
    truncated: bool
    raw_content_chars: int = Field(ge=0)


class MCPServerHealth(ImmutableModel):
    name: str
    namespace: str
    reachable: bool
    initialized: bool
    tool_count: int = Field(ge=0)
    latency_ms: int | None = Field(default=None, ge=0)
    error: str | None = None
