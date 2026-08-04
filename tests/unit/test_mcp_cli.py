from typing import Self

from typer.testing import CliRunner

from repo_context_forge.cli import main as cli
from repo_context_forge.mcp_client.errors import MCPServerUnavailable, MCPToolArgumentsInvalid
from repo_context_forge.models.mcp import (
    MCPContentItem,
    MCPServerHealth,
    MCPServerSummary,
    MCPToolDefinition,
    MCPToolResult,
)

runner = CliRunner()


def _tool() -> MCPToolDefinition:
    return MCPToolDefinition(
        server_name="symbols",
        namespace="symbols",
        original_name="find_symbol_definitions",
        qualified_name="symbols.find_symbol_definitions",
        description="Find exact static Python definitions.",
        input_schema={
            "type": "object",
            "properties": {"workspace": {"type": "string"}},
            "required": ["workspace"],
            "additionalProperties": False,
        },
    )


class FakeManager:
    def __init__(self, *, error: Exception | None = None, error_result: bool = False) -> None:
        self.error = error
        self.error_result = error_result

    async def __aenter__(self) -> Self:
        if self.error:
            raise self.error
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def list_servers(self) -> list[MCPServerSummary]:
        return [
            MCPServerSummary(
                name="symbols",
                namespace="symbols",
                transport="stdio",
                enabled=True,
            )
        ]

    async def health_check(self, server_name: str | None = None) -> list[MCPServerHealth]:
        return [
            MCPServerHealth(
                name="symbols",
                namespace="symbols",
                reachable=True,
                initialized=True,
                tool_count=1,
                latency_ms=2,
            )
        ]

    async def discover_tools(self) -> list[MCPToolDefinition]:
        return [_tool()]

    async def get_tool(self, qualified_name: str) -> MCPToolDefinition:
        return _tool()

    async def call_tool(self, request: object) -> MCPToolResult:
        return MCPToolResult(
            qualified_name="symbols.find_symbol_definitions",
            server_name="symbols",
            is_error=self.error_result,
            content=[MCPContentItem(type="text", text="result")],
            duration_ms=1,
            truncated=False,
            raw_content_chars=6,
        )


def test_mcp_servers_is_configuration_only(monkeypatch: object) -> None:
    monkeypatch.setattr(cli, "_mcp_manager", lambda _: FakeManager())  # type: ignore[attr-defined]
    result = runner.invoke(cli.app, ["mcp", "servers"])
    assert result.exit_code == 0
    assert "status=configured" in result.stdout


def test_mcp_health_tools_and_tool_inspection(monkeypatch: object) -> None:
    monkeypatch.setattr(cli, "_mcp_manager", lambda _: FakeManager())  # type: ignore[attr-defined]
    assert runner.invoke(cli.app, ["mcp", "health"]).exit_code == 0
    listed = runner.invoke(cli.app, ["mcp", "tools"])
    assert "symbols.find_symbol_definitions" in listed.stdout
    inspected = runner.invoke(cli.app, ["mcp", "tool", "symbols.find_symbol_definitions"])
    assert inspected.exit_code == 0
    assert '"additionalProperties": false' in inspected.stdout


def test_mcp_manual_call_and_safe_failures(monkeypatch: object) -> None:
    monkeypatch.setattr(cli, "_mcp_manager", lambda _: FakeManager())  # type: ignore[attr-defined]
    valid = runner.invoke(
        cli.app,
        ["mcp", "call", "symbols.find_symbol_definitions", "--arguments", '{"workspace":"demo"}'],
    )
    assert valid.exit_code == 0
    assert "result" in valid.stdout
    assert (
        runner.invoke(
            cli.app, ["mcp", "call", "symbols.find_symbol_definitions", "--arguments", "[]"]
        ).exit_code
        != 0
    )
    assert (
        runner.invoke(
            cli.app, ["mcp", "call", "symbols.find_symbol_definitions", "--arguments", "not-json"]
        ).exit_code
        != 0
    )

    monkeypatch.setattr(cli, "_mcp_manager", lambda _: FakeManager(error_result=True))  # type: ignore[attr-defined]
    assert (
        runner.invoke(
            cli.app, ["mcp", "call", "symbols.find_symbol_definitions", "--arguments", "{}"]
        ).exit_code
        != 0
    )


def test_mcp_errors_and_llm_definitions(monkeypatch: object) -> None:
    monkeypatch.setattr(cli, "_mcp_manager", lambda _: FakeManager())  # type: ignore[attr-defined]
    converted = runner.invoke(cli.app, ["mcp", "llm-tools"])
    assert converted.exit_code == 0
    assert "symbols__find_symbol_definitions" in converted.stdout

    monkeypatch.setattr(  # type: ignore[attr-defined]
        cli, "_mcp_manager", lambda _: FakeManager(error=MCPServerUnavailable("unavailable"))
    )
    failed = runner.invoke(cli.app, ["mcp", "health"])
    assert failed.exit_code != 0
    assert "unavailable" in failed.output

    monkeypatch.setattr(  # type: ignore[attr-defined]
        cli,
        "_mcp_manager",
        lambda _: FakeManager(error=MCPToolArgumentsInvalid("arguments invalid")),
    )
    failed = runner.invoke(cli.app, ["mcp", "tools"])
    assert failed.exit_code != 0
    assert "arguments invalid" in failed.output
