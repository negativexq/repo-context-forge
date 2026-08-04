"""Stable conversion of discovered MCP tools for local LLM providers."""

import json

from repo_context_forge.config import LLMConfig
from repo_context_forge.llm.errors import ModelConfigurationError
from repo_context_forge.models.llm import ToolDefinition
from repo_context_forge.models.mcp import MCPToolDefinition


class ToolRegistry:
    """Expose canonical MCP tools and reversible provider-safe function names."""

    def __init__(self, tools: list[MCPToolDefinition], limits: LLMConfig) -> None:
        self._limits = limits
        self._tools: dict[str, MCPToolDefinition] = {}
        self._llm_names: dict[str, str] = {}
        for tool in sorted(tools, key=lambda item: item.qualified_name):
            if tool.qualified_name in self._tools:
                raise ModelConfigurationError(f"duplicate MCP tool {tool.qualified_name}")
            encoded = encode_llm_tool_name(tool.qualified_name)
            if encoded in self._llm_names:
                raise ModelConfigurationError("encoded LLM tool names collide")
            self._tools[tool.qualified_name] = tool
            self._llm_names[encoded] = tool.qualified_name
        if len(self._tools) > limits.max_tool_definitions:
            raise ModelConfigurationError("MCP tools exceed the configured LLM tool limit")
        schema_chars = len(
            json.dumps(
                [item.input_schema for item in self.list_tools()],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        if schema_chars > limits.max_tool_schema_chars:
            raise ModelConfigurationError("MCP tool schemas exceed the configured LLM size limit")

    def list_tools(self) -> list[MCPToolDefinition]:
        return sorted(self._tools.values(), key=lambda item: item.qualified_name)

    def get_tool(self, qualified_name: str) -> MCPToolDefinition:
        try:
            return self._tools[qualified_name]
        except KeyError as exc:
            raise ModelConfigurationError(f"MCP tool {qualified_name} is unknown") from exc

    def to_llm_tool_definitions(self) -> list[ToolDefinition]:
        return [
            ToolDefinition(
                name=encode_llm_tool_name(tool.qualified_name),
                description=tool.description,
                input_schema=tool.input_schema,
            )
            for tool in self.list_tools()
        ]

    def canonical_name_for_llm(self, llm_name: str) -> str:
        try:
            return self._llm_names[llm_name]
        except KeyError as exc:
            raise ModelConfigurationError(f"LLM tool name {llm_name} is unknown") from exc


def encode_llm_tool_name(qualified_name: str) -> str:
    """Encode one canonical namespace separator for OpenAI-compatible providers."""
    parts = qualified_name.split(".")
    if len(parts) != 2 or "__" in qualified_name:
        raise ModelConfigurationError("MCP qualified tool name cannot be encoded safely")
    return "__".join(parts)
