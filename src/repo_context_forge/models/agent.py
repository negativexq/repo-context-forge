"""Project-owned models for bounded, source-grounded agent runs."""

import re
from typing import Literal

from pydantic import Field, field_validator

from .llm import ChatResponse
from .repository import ImmutableModel

AgentSourceType = Literal[
    "file", "symbol", "search_match", "dependency", "git", "context_artifact", "unknown"
]
AgentToolStatus = Literal["requested", "success", "error", "timeout", "rejected"]


class AgentSourceReference(ImmutableModel):
    relative_path: str
    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    source_type: AgentSourceType
    tool_name: str
    note: str | None = None


class AgentToolCall(ImmutableModel):
    iteration: int = Field(ge=1)
    llm_tool_name: str
    qualified_tool_name: str
    arguments: dict[str, object] = Field(default_factory=dict)
    status: AgentToolStatus
    duration_ms: int | None = Field(default=None, ge=0)
    result_chars: int = Field(default=0, ge=0)
    error: str | None = None


class AgentIteration(ImmutableModel):
    index: int = Field(ge=1)
    model_response: ChatResponse
    tool_calls: list[AgentToolCall] = Field(default_factory=list)
    duration_ms: int = Field(ge=0)


class UnsupportedClaim(ImmutableModel):
    claim: str
    reason: str


class AgentAnswer(ImmutableModel):
    workspace: str
    model: str
    question: str
    answer: str
    sources: list[AgentSourceReference] = Field(default_factory=list)
    tool_calls: list[AgentToolCall] = Field(default_factory=list)
    iterations: int = Field(ge=1)
    total_duration_ms: int = Field(ge=0)
    warnings: list[str] = Field(default_factory=list)
    unsupported_claims: list[UnsupportedClaim] = Field(default_factory=list)
    truncated: bool = False


class AgentRunRequest(ImmutableModel):
    workspace: str = Field(min_length=1, max_length=200)
    question: str
    model_name: str | None = None
    allowed_servers: list[str] | None = Field(default=None, max_length=100)
    allowed_tools: list[str] | None = Field(default=None, max_length=100)

    @field_validator("question")
    @classmethod
    def reject_empty_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("agent question must not be empty")
        return value

    @field_validator("workspace", "model_name")
    @classmethod
    def validate_named_identifier(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value):
            raise ValueError("agent identifier is invalid")
        return value

    @field_validator("allowed_servers")
    @classmethod
    def validate_servers(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and any(
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", item) for item in value
        ):
            raise ValueError("agent server filter is invalid")
        return value

    @field_validator("allowed_tools")
    @classmethod
    def validate_tools(cls, value: list[str] | None) -> list[str] | None:
        pattern = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\.[A-Za-z0-9][A-Za-z0-9_-]*")
        if value is not None and any(not pattern.fullmatch(item) for item in value):
            raise ValueError("agent tool filter must use canonical namespace.tool names")
        return value


class AgentRunTrace(ImmutableModel):
    request: AgentRunRequest
    iterations: list[AgentIteration] = Field(default_factory=list)
    final_answer: AgentAnswer | None = None
    failure: str | None = None
