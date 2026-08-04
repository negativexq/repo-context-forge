import asyncio
from collections.abc import Mapping

import pytest
from mcp.types import CallToolResult, TextContent, Tool

from repo_context_forge.config import LLMConfig, MCPConfig, MCPServerConfig
from repo_context_forge.core.tool_registry import ToolRegistry, encode_llm_tool_name
from repo_context_forge.llm.errors import ModelConfigurationError
from repo_context_forge.mcp_client.connection import MCPServerConnection
from repo_context_forge.mcp_client.errors import (
    MCPServerInitializationFailed,
    MCPToolNotAllowed,
    MCPToolTimeout,
    MCPToolUnknown,
)
from repo_context_forge.mcp_client.manager import MCPClientManager
from repo_context_forge.models.mcp import MCPToolCallRequest, MCPToolDefinition


class FakeBackend:
    def __init__(
        self,
        tools: list[Tool],
        *,
        start_error: Exception | None = None,
        call_delay: float = 0,
    ) -> None:
        self.tools = tools
        self.start_error = start_error
        self.call_delay = call_delay
        self.started = 0
        self.stopped = 0
        self.discoveries = 0
        self.calls: list[tuple[str, Mapping[str, object]]] = []

    async def start(self) -> None:
        self.started += 1
        if self.start_error:
            raise self.start_error

    async def stop(self) -> None:
        self.stopped += 1

    async def list_tools(self) -> list[Tool]:
        self.discoveries += 1
        return self.tools

    async def call_tool(
        self, name: str, arguments: Mapping[str, object], timeout_seconds: float
    ) -> CallToolResult:
        if self.call_delay:
            await asyncio.sleep(self.call_delay)
        self.calls.append((name, arguments))
        return CallToolResult(content=[TextContent(type="text", text="ok")])


def _config() -> MCPConfig:
    return MCPConfig(
        servers={
            "repository": MCPServerConfig(command="uv", namespace="repository"),
            "symbols": MCPServerConfig(command="uv", namespace="symbols"),
        }
    )


def _sdk_tool(name: str = "lookup") -> Tool:
    return Tool(
        name=name,
        description="Look up one item.",
        inputSchema={
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
            "additionalProperties": False,
        },
    )


def test_connection_caches_discovery_validates_and_stops() -> None:
    async def scenario() -> None:
        limits = _config()
        backend = FakeBackend([_sdk_tool()])
        connection = MCPServerConnection(
            "repository", limits.servers["repository"], limits, backend=backend
        )
        await connection.start()
        await connection.start()
        assert len(await connection.list_tools()) == 1
        assert len(await connection.list_tools()) == 1
        assert backend.discoveries == 1
        result = await connection.call_tool("lookup", {"name": "Widget"})
        assert result.content[0].text == "ok"
        await connection.stop()
        assert backend.started == 1
        assert backend.stopped == 1

    asyncio.run(scenario())


def test_connection_rejects_denied_and_unknown_tools() -> None:
    async def scenario() -> None:
        limits = MCPConfig(
            servers={
                "repository": MCPServerConfig(
                    command="uv", namespace="repository", allowed_tools=["allowed"]
                )
            }
        )
        connection = MCPServerConnection(
            "repository",
            limits.servers["repository"],
            limits,
            backend=FakeBackend([_sdk_tool("allowed")]),
        )
        await connection.start()
        with pytest.raises(MCPToolNotAllowed):
            await connection.call_tool("denied", {})
        await connection.stop()

        wildcard = limits.model_copy(
            update={
                "servers": {"repository": MCPServerConfig(command="uv", namespace="repository")}
            }
        )
        open_connection = MCPServerConnection(
            "repository",
            wildcard.servers["repository"],
            wildcard,
            backend=FakeBackend([_sdk_tool("allowed")]),
        )
        await open_connection.start()
        with pytest.raises(MCPToolUnknown):
            await open_connection.call_tool("missing", {})
        await open_connection.stop()

    asyncio.run(scenario())


def test_manager_isolates_failure_routes_and_shuts_down_all() -> None:
    async def scenario() -> None:
        config = _config()
        good_backend = FakeBackend([_sdk_tool("read")])
        bad_backend = FakeBackend([], start_error=MCPServerInitializationFailed("failed"))
        good = MCPServerConnection(
            "repository", config.servers["repository"], config, backend=good_backend
        )
        bad = MCPServerConnection("symbols", config.servers["symbols"], config, backend=bad_backend)
        manager = MCPClientManager(config, connections={"symbols": bad, "repository": good})
        async with manager:
            tools = await manager.discover_tools()
            assert [tool.qualified_name for tool in tools] == ["repository.read"]
            result = await manager.call_tool(
                MCPToolCallRequest(qualified_name="repository.read", arguments={"name": "A"})
            )
            assert result.server_name == "repository"
            health = await manager.health_check()
            assert {item.name for item in health} == {"repository", "symbols"}
            assert any(not item.reachable for item in health)
        assert good_backend.stopped == 1
        assert bad_backend.stopped >= 1

    asyncio.run(scenario())


def test_manager_requires_qualified_names_and_enforces_total_limit() -> None:
    async def scenario() -> None:
        config = _config().model_copy(update={"max_total_tools": 1})
        connections = {
            name: MCPServerConnection(name, server, config, backend=FakeBackend([_sdk_tool(name)]))
            for name, server in config.servers.items()
        }
        manager = MCPClientManager(config, connections=connections)
        async with manager:
            with pytest.raises(MCPToolUnknown):
                await manager.get_tool("unqualified")
            with pytest.raises(Exception, match="too many tools"):
                await manager.discover_tools()

    asyncio.run(scenario())


def test_connection_enforces_execution_timeout() -> None:
    async def scenario() -> None:
        config = _config()
        connection = MCPServerConnection(
            "repository",
            config.servers["repository"],
            config,
            backend=FakeBackend([_sdk_tool()], call_delay=0.02),
        )
        await connection.start()
        with pytest.raises(MCPToolTimeout, match="timed out"):
            await connection.call_tool("lookup", {"name": "A"}, timeout_seconds=0.001)
        await connection.stop()

    asyncio.run(scenario())


def test_tool_registry_preserves_schema_and_uses_reversible_safe_names() -> None:
    tool = MCPToolDefinition(
        server_name="symbols",
        namespace="symbols",
        original_name="find_symbol",
        qualified_name="symbols.find_symbol",
        description="Find one symbol.",
        input_schema={"type": "object", "additionalProperties": False},
    )
    registry = ToolRegistry([tool], LLMConfig())
    converted = registry.to_llm_tool_definitions()
    assert converted[0].name == "symbols__find_symbol"
    assert converted[0].input_schema == tool.input_schema
    assert registry.canonical_name_for_llm(converted[0].name) == tool.qualified_name
    assert encode_llm_tool_name(tool.qualified_name) == converted[0].name
    assert registry.get_tool(tool.qualified_name) == tool
    with pytest.raises(ModelConfigurationError, match="unknown"):
        registry.get_tool("symbols.missing")
    with pytest.raises(ModelConfigurationError, match="unknown"):
        registry.canonical_name_for_llm("symbols__missing")
    with pytest.raises(ModelConfigurationError, match="encoded"):
        encode_llm_tool_name("not-qualified")


def test_tool_registry_enforces_llm_limits_and_collisions() -> None:
    tool = MCPToolDefinition(
        server_name="server",
        namespace="safe",
        original_name="tool",
        qualified_name="safe.tool",
        description="Description.",
        input_schema={"type": "object"},
    )
    with pytest.raises(ModelConfigurationError, match="tool limit"):
        ToolRegistry(
            [tool], LLMConfig(max_tool_definitions=1).model_copy(update={"max_tool_definitions": 0})
        )
    with pytest.raises(ModelConfigurationError, match="duplicate"):
        ToolRegistry([tool, tool], LLMConfig())
