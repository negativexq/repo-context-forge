"""Lifecycle and routing across configured local MCP servers."""

import re
from collections.abc import Callable, Mapping

from repo_context_forge.config import MCPConfig
from repo_context_forge.models.mcp import (
    MCPServerHealth,
    MCPServerSummary,
    MCPToolCallRequest,
    MCPToolDefinition,
    MCPToolResult,
)

from .connection import MCPServerConnection
from .errors import (
    MCPClientError,
    MCPConfigurationError,
    MCPServerDisabled,
    MCPServerUnavailable,
    MCPServerUnknown,
    MCPToolDiscoveryFailed,
    MCPToolUnknown,
)
from .schemas import serialized_json_chars

ConnectionFactory = Callable[[str], MCPServerConnection]


class MCPClientManager:
    """Eagerly start enabled servers and isolate independent server failures."""

    def __init__(
        self,
        config: MCPConfig,
        *,
        connections: Mapping[str, MCPServerConnection] | None = None,
        connection_factory: ConnectionFactory | None = None,
    ) -> None:
        self._config = config
        if connections is not None:
            self._connections = dict(connections)
        else:
            factory = connection_factory or self._default_connection
            self._connections = {
                name: factory(name)
                for name, server in sorted(config.servers.items())
                if server.enabled
            }
        self._started = False
        self._tools: dict[str, MCPToolDefinition] | None = None

    async def start(self) -> None:
        if self._started:
            return
        self._started = True
        for name in sorted(self._connections):
            try:
                await self._connections[name].start()
            except MCPClientError:
                continue

    async def stop(self) -> None:
        errors: list[str] = []
        for name in sorted(self._connections, reverse=True):
            connection = self._connections[name]
            if connection.status in {"configured", "stopped"}:
                continue
            try:
                await connection.stop()
            except MCPClientError:
                errors.append(name)
        self._started = False
        self._tools = None
        if errors:
            raise MCPServerUnavailable(
                f"MCP shutdown failed for {len(errors)} configured server(s)"
            )

    async def __aenter__(self) -> "MCPClientManager":
        await self.start()
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        await self.stop()

    async def list_servers(self) -> list[MCPServerSummary]:
        summaries: list[MCPServerSummary] = []
        for name, server in sorted(self._config.servers.items()):
            connection = self._connections.get(name)
            summaries.append(
                MCPServerSummary(
                    name=name,
                    namespace=server.namespace,
                    transport="stdio",
                    enabled=server.enabled,
                    status=connection.status if connection is not None else "configured",
                    tool_count=0,
                    error=connection.error if connection is not None else None,
                )
            )
        return summaries

    async def health_check(self, server_name: str | None = None) -> list[MCPServerHealth]:
        await self.start()
        names = [server_name] if server_name is not None else sorted(self._config.servers)
        results: list[MCPServerHealth] = []
        for name in names:
            server = self._config.servers.get(name)
            if server is None:
                raise MCPServerUnknown(f"MCP server {name} is unknown")
            if not server.enabled:
                if server_name is not None:
                    raise MCPServerDisabled(f"MCP server {name} is disabled")
                continue
            results.append(await self._connections[name].health_check())
        return results

    async def discover_tools(self, *, refresh: bool = False) -> list[MCPToolDefinition]:
        await self.start()
        if self._tools is not None and not refresh:
            return sorted(self._tools.values(), key=lambda item: item.qualified_name)
        tools: dict[str, MCPToolDefinition] = {}
        schema_chars = 0
        for name in sorted(self._connections):
            connection = self._connections[name]
            if connection.status != "ready":
                continue
            try:
                server_tools = await connection.list_tools(refresh=refresh)
            except MCPClientError:
                continue
            for tool in server_tools:
                if tool.qualified_name in tools:
                    raise MCPToolDiscoveryFailed(
                        f"qualified MCP tool collision: {tool.qualified_name}"
                    )
                tools[tool.qualified_name] = tool
                schema_chars += serialized_json_chars(tool.input_schema)
                if len(tools) > self._config.max_total_tools:
                    raise MCPToolDiscoveryFailed("configured MCP servers returned too many tools")
                if schema_chars > self._config.max_tool_schema_chars:
                    raise MCPToolDiscoveryFailed(
                        "configured MCP tool schemas exceed the total size limit"
                    )
        self._tools = tools
        return sorted(tools.values(), key=lambda item: item.qualified_name)

    async def get_tool(self, qualified_name: str) -> MCPToolDefinition:
        _split_qualified_name(qualified_name)
        tools = {item.qualified_name: item for item in await self.discover_tools()}
        tool = tools.get(qualified_name)
        if tool is None:
            raise MCPToolUnknown(f"MCP tool {qualified_name} is unknown")
        return tool

    async def call_tool(self, request: MCPToolCallRequest) -> MCPToolResult:
        namespace, tool_name = _split_qualified_name(request.qualified_name)
        tool = await self.get_tool(request.qualified_name)
        if tool.namespace != namespace or tool.original_name != tool_name:
            raise MCPToolUnknown(f"MCP tool {request.qualified_name} is unknown")
        connection = self._connections.get(tool.server_name)
        if connection is None:
            raise MCPServerUnavailable(f"MCP server {tool.server_name} is unavailable")
        return await connection.call_tool(tool.original_name, request.arguments)

    def _default_connection(self, name: str) -> MCPServerConnection:
        server = self._config.servers.get(name)
        if server is None:
            raise MCPConfigurationError(f"MCP server {name} is not configured")
        return MCPServerConnection(name, server, self._config)


def _split_qualified_name(value: str) -> tuple[str, str]:
    parts = value.split(".")
    identifier = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    if len(parts) != 2 or not all(identifier.fullmatch(part) for part in parts):
        raise MCPToolUnknown("MCP tool name must be qualified as namespace.tool")
    return parts[0], parts[1]
