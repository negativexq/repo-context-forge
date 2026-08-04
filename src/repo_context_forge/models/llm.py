"""Project-owned typed models for local LLM requests and responses."""

from typing import Literal

from pydantic import Field, field_validator, model_validator

from .repository import ImmutableModel

MessageRole = Literal["system", "user", "assistant", "tool"]


class ToolCall(ImmutableModel):
    id: str = Field(min_length=1, max_length=500)
    name: str = Field(min_length=1, max_length=200)
    arguments: dict[str, object] = Field(default_factory=dict)


class ChatMessage(ImmutableModel):
    role: MessageRole
    content: str | None = None
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)


class ToolDefinition(ImmutableModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=2_000)
    input_schema: dict[str, object]

    @field_validator("input_schema")
    @classmethod
    def validate_object_schema(cls, value: dict[str, object]) -> dict[str, object]:
        if value.get("type") != "object":
            raise ValueError("tool input schema must describe an object")
        return value


class ChatRequest(ImmutableModel):
    model: str = Field(min_length=1, max_length=200)
    messages: list[ChatMessage] = Field(min_length=1)
    tools: list[ToolDefinition] = Field(default_factory=list)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_output_tokens: int | None = Field(default=None, gt=0)


class UsageMetadata(ImmutableModel):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class ChatResponse(ImmutableModel):
    model: str
    message: ChatMessage
    finish_reason: str | None = None
    usage: UsageMetadata | None = None
    duration_ms: int = Field(ge=0)
    raw_response_id: str | None = None

    @model_validator(mode="after")
    def validate_assistant_output(self) -> "ChatResponse":
        if not self.message.content and not self.message.tool_calls:
            raise ValueError("assistant response must contain content or tool calls")
        return self


class ModelHealth(ImmutableModel):
    configured_name: str
    provider: str
    model: str
    reachable: bool
    model_available: bool
    latency_ms: int | None = Field(default=None, ge=0)
    error: str | None = None


class ModelSummary(ImmutableModel):
    name: str
    provider: str
    model: str
    enabled: bool
    tool_calling: bool
    base_url: str
