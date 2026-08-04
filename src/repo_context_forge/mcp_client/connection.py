"""One explicit stdio MCP process and initialized client session."""

import asyncio
import os
import tempfile
import time
from collections.abc import Callable, Mapping
from contextlib import AsyncExitStack
from datetime import timedelta
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TextIO

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult, Tool

from repo_context_forge.config import MCPConfig, MCPServerConfig
from repo_context_forge.models.mcp import (
    MCPServerHealth,
    MCPServerStatus,
    MCPToolDefinition,
    MCPToolResult,
)

from .base import MCPConnectionBackend
from .errors import (
    MCPClientError,
    MCPServerInitializationFailed,
    MCPServerStartupFailed,
    MCPServerTimeout,
    MCPServerUnavailable,
    MCPToolDiscoveryFailed,
    MCPToolExecutionFailed,
    MCPToolNotAllowed,
    MCPToolTimeout,
    MCPToolUnknown,
)
from .result_normalizer import normalize_tool_result
from .schemas import create_tool_definition, validate_tool_arguments

_INHERITED_ENVIRONMENT = {
    "HOME",
    "LANG",
    "LC_ALL",
    "PATH",
    "PYTHONDONTWRITEBYTECODE",
    "PYTHONPATH",
    "PYTHONUNBUFFERED",
    "UV_CACHE_DIR",
    "UV_LINK_MODE",
    "VIRTUAL_ENV",
}


class SDKStdioBackend:
    """Keep all official MCP SDK lifecycle objects inside the client boundary."""

    def __init__(self, config: MCPServerConfig, *, startup_timeout: float) -> None:
        self._config = config
        self._startup_timeout = startup_timeout
        self._stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None
        self._stderr: TextIO | None = None

    async def start(self) -> None:
        if self._session is not None:
            return
        stack = AsyncExitStack()
        stderr = tempfile.TemporaryFile(mode="w+", encoding="utf-8")
        try:
            parameters = StdioServerParameters(
                command=self._config.command,
                args=self._config.args,
                env=_child_environment(self._config.env),
                cwd=Path.cwd(),
            )
            read_stream, write_stream = await stack.enter_async_context(
                stdio_client(parameters, errlog=stderr)
            )
        except Exception as exc:
            await stack.aclose()
            stderr.close()
            raise MCPServerStartupFailed("MCP stdio server process failed to start") from exc
        try:
            session = await stack.enter_async_context(
                ClientSession(
                    read_stream,
                    write_stream,
                    read_timeout_seconds=timedelta(seconds=self._startup_timeout),
                )
            )
            await session.initialize()
        except Exception as exc:
            await stack.aclose()
            stderr.close()
            raise MCPServerInitializationFailed("MCP server session initialization failed") from exc
        self._stack = stack
        self._session = session
        self._stderr = stderr

    async def stop(self) -> None:
        stack, self._stack = self._stack, None
        self._session = None
        stderr, self._stderr = self._stderr, None
        try:
            if stack is not None:
                await stack.aclose()
        finally:
            if stderr is not None:
                stderr.close()

    async def list_tools(self) -> list[Tool]:
        session = self._required_session()
        tools: list[Tool] = []
        cursor: str | None = None
        while True:
            result = await session.list_tools(cursor=cursor)
            tools.extend(result.tools)
            cursor = result.nextCursor
            if cursor is None:
                return tools

    async def call_tool(
        self, name: str, arguments: Mapping[str, object], timeout_seconds: float
    ) -> CallToolResult:
        return await self._required_session().call_tool(
            name,
            dict(arguments),
            read_timeout_seconds=timedelta(seconds=timeout_seconds),
        )

    def _required_session(self) -> ClientSession:
        if self._session is None:
            raise MCPServerUnavailable("MCP server session is not initialized")
        return self._session


class MCPServerConnection:
    """Validate and route calls for one configured MCP server."""

    def __init__(
        self,
        name: str,
        config: MCPServerConfig,
        limits: MCPConfig,
        *,
        backend: MCPConnectionBackend | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.name = name
        self.config = config
        self._limits = limits
        self._backend = backend or SDKStdioBackend(
            config, startup_timeout=limits.startup_timeout_seconds
        )
        self._monotonic = monotonic
        self._status: MCPServerStatus = "configured"
        self._error: str | None = None
        self._tools: dict[str, MCPToolDefinition] | None = None

    @property
    def status(self) -> MCPServerStatus:
        return self._status

    @property
    def error(self) -> str | None:
        return self._error

    async def start(self) -> None:
        if self._status == "ready":
            return
        if not self.config.enabled:
            raise MCPServerUnavailable(f"MCP server {self.name} is disabled")
        self._status = "starting"
        self._error = None
        try:
            async with asyncio.timeout(self._limits.startup_timeout_seconds):
                await self._backend.start()
            self._status = "ready"
        except TimeoutError as exc:
            self._status = "failed"
            self._error = "startup timed out"
            await self._safe_backend_stop()
            raise MCPServerTimeout(f"MCP server {self.name} startup timed out") from exc
        except MCPClientError as exc:
            self._status = "failed"
            self._error = str(exc)
            await self._safe_backend_stop()
            raise
        except Exception as exc:
            self._status = "failed"
            self._error = "startup failed"
            await self._safe_backend_stop()
            raise MCPServerStartupFailed(f"MCP server {self.name} failed to start") from exc

    async def stop(self) -> None:
        try:
            async with asyncio.timeout(self._limits.shutdown_timeout_seconds):
                await self._backend.stop()
        except TimeoutError as exc:
            raise MCPServerTimeout(f"MCP server {self.name} shutdown timed out") from exc
        finally:
            self._status = "stopped"
            self._tools = None

    async def health_check(self) -> MCPServerHealth:
        started = self._monotonic()
        try:
            if self._status != "ready":
                await self.start()
            tools = await self.list_tools()
            return MCPServerHealth(
                name=self.name,
                namespace=self.config.namespace,
                reachable=True,
                initialized=True,
                tool_count=len(tools),
                latency_ms=int((self._monotonic() - started) * 1_000),
            )
        except MCPClientError as exc:
            self._status = "failed"
            self._error = str(exc)
            return MCPServerHealth(
                name=self.name,
                namespace=self.config.namespace,
                reachable=False,
                initialized=False,
                tool_count=0,
                latency_ms=int((self._monotonic() - started) * 1_000),
                error=str(exc),
            )

    async def list_tools(self, *, refresh: bool = False) -> list[MCPToolDefinition]:
        if self._status != "ready":
            raise MCPServerUnavailable(f"MCP server {self.name} is not ready")
        if self._tools is not None and not refresh:
            return sorted(self._tools.values(), key=lambda item: item.qualified_name)
        try:
            async with asyncio.timeout(self._limits.startup_timeout_seconds):
                sdk_tools = await self._backend.list_tools()
        except TimeoutError as exc:
            raise MCPServerTimeout(f"MCP server {self.name} tool discovery timed out") from exc
        except MCPClientError:
            raise
        except Exception as exc:
            raise MCPToolDiscoveryFailed(f"MCP server {self.name} tool discovery failed") from exc
        if len(sdk_tools) > self._limits.max_tools_per_server:
            raise MCPToolDiscoveryFailed(f"MCP server {self.name} returned too many tools")
        discovered: dict[str, MCPToolDefinition] = {}
        for sdk_tool in sdk_tools:
            tool = create_tool_definition(
                server_name=self.name,
                namespace=self.config.namespace,
                name=sdk_tool.name,
                description=sdk_tool.description,
                input_schema=sdk_tool.inputSchema,
                max_schema_chars=self._limits.max_tool_schema_chars,
            )
            if tool.original_name in discovered:
                raise MCPToolDiscoveryFailed(
                    f"MCP server {self.name} returned duplicate tool {tool.original_name}"
                )
            if not _tool_allowed(tool.original_name, self.config.allowed_tools):
                continue
            discovered[tool.original_name] = tool
        self._tools = discovered
        return sorted(discovered.values(), key=lambda item: item.qualified_name)

    async def call_tool(
        self,
        tool_name: str,
        arguments: Mapping[str, object],
        *,
        timeout_seconds: float | None = None,
    ) -> MCPToolResult:
        tools = {item.original_name: item for item in await self.list_tools()}
        tool = tools.get(tool_name)
        if tool is None:
            if not _tool_allowed(tool_name, self.config.allowed_tools):
                raise MCPToolNotAllowed(f"MCP tool {self.config.namespace}.{tool_name} is denied")
            raise MCPToolUnknown(f"MCP tool {self.config.namespace}.{tool_name} is unknown")
        validate_tool_arguments(tool, arguments)
        timeout = timeout_seconds or self._limits.default_tool_timeout_seconds
        if timeout <= 0 or timeout > 600:
            raise MCPToolTimeout(f"MCP tool {tool.qualified_name} timeout is invalid")
        started = self._monotonic()
        try:
            async with asyncio.timeout(timeout):
                result = await self._backend.call_tool(tool.original_name, arguments, timeout)
        except TimeoutError as exc:
            raise MCPToolTimeout(f"MCP tool {tool.qualified_name} timed out") from exc
        except MCPClientError:
            raise
        except Exception as exc:
            raise MCPToolExecutionFailed(f"MCP tool {tool.qualified_name} failed") from exc
        return normalize_tool_result(
            result,
            qualified_name=tool.qualified_name,
            server_name=self.name,
            duration_ms=int((self._monotonic() - started) * 1_000),
            max_chars=self._limits.max_tool_result_chars,
        )

    async def _safe_backend_stop(self) -> None:
        try:
            await self._backend.stop()
        except Exception:
            pass


def _child_environment(configured: Mapping[str, str]) -> dict[str, str]:
    environment = {name: os.environ[name] for name in _INHERITED_ENVIRONMENT if name in os.environ}
    environment.update(configured)
    environment["LANG"] = "C.UTF-8"
    environment["LC_ALL"] = "C.UTF-8"
    environment["PYTHONUNBUFFERED"] = "1"
    return environment


def _tool_allowed(name: str, patterns: list[str]) -> bool:
    return any(fnmatchcase(name, pattern) for pattern in patterns)
