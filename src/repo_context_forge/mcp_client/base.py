"""Replaceable MCP transport boundary used by server connections."""

from collections.abc import Mapping
from typing import Protocol

from mcp.types import CallToolResult, Tool


class MCPConnectionBackend(Protocol):
    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    async def list_tools(self) -> list[Tool]: ...

    async def call_tool(
        self, name: str, arguments: Mapping[str, object], timeout_seconds: float
    ) -> CallToolResult: ...
