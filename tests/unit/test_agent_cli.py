from typing import cast

from typer.testing import CliRunner

from repo_context_forge.cli import main as cli
from repo_context_forge.models.agent import (
    AgentAnswer,
    AgentIteration,
    AgentRunRequest,
    AgentRunTrace,
    AgentSourceReference,
    AgentToolCall,
)
from repo_context_forge.models.llm import ChatMessage, ChatResponse
from repo_context_forge.models.mcp import MCPToolDefinition

runner = CliRunner()


class FakeRuntime:
    async def run(self, request: AgentRunRequest) -> AgentAnswer:
        assert request.workspace == "demo"
        return _answer()

    async def run_with_trace(self, request: AgentRunRequest) -> AgentRunTrace:
        response = ChatResponse(
            model="qwen3:4b",
            message=ChatMessage(role="assistant", content="Answer."),
            finish_reason="stop",
            duration_ms=2,
        )
        return AgentRunTrace(
            request=request,
            iterations=[AgentIteration(index=1, model_response=response, duration_ms=2)],
            final_answer=_answer(),
        )

    async def available_tools(self, request: AgentRunRequest) -> list[MCPToolDefinition]:
        assert request.allowed_servers == ["symbols"]
        return [
            MCPToolDefinition(
                server_name="symbols",
                namespace="symbols",
                original_name="find_symbol_definitions",
                qualified_name="symbols.find_symbol_definitions",
                description="Find definitions.",
                input_schema={"type": "object"},
            )
        ]


class FailingRuntime(FakeRuntime):
    async def run(self, request: AgentRunRequest) -> AgentAnswer:
        del request
        raise ValueError("safe agent failure")


def _answer() -> AgentAnswer:
    source = AgentSourceReference(
        relative_path="src/demo.py",
        start_line=4,
        end_line=14,
        source_type="symbol",
        tool_name="symbols.find_symbol_definitions",
    )
    return AgentAnswer(
        workspace="demo",
        model="qwen-local",
        question="Where?",
        answer="Answer. Source: src/demo.py:4-14",
        sources=[source],
        tool_calls=[
            AgentToolCall(
                iteration=1,
                llm_tool_name="symbols__find_symbol_definitions",
                qualified_tool_name="symbols.find_symbol_definitions",
                arguments={"workspace": "demo", "name": "Widget"},
                status="success",
                duration_ms=1,
                result_chars=20,
            )
        ],
        iterations=1,
        total_duration_ms=3,
    )


def test_agent_ask_trace_and_filtered_tools(monkeypatch: object) -> None:
    monkeypatch.setattr(cli, "_agent_runtime", lambda _: FakeRuntime())  # type: ignore[attr-defined]
    asked = runner.invoke(cli.app, ["agent", "ask", "demo", "Where?"])
    assert asked.exit_code == 0
    assert "src/demo.py:4-14" in asked.stdout
    assert "tool_calls=1" in asked.stdout

    traced = runner.invoke(cli.app, ["agent", "trace", "demo", "Where?"])
    assert traced.exit_code == 0
    assert "iteration=1" in traced.stdout
    assert "raw" not in traced.stdout

    tools = runner.invoke(cli.app, ["agent", "tools", "demo", "--server", "symbols"])
    assert tools.exit_code == 0
    assert "symbols__find_symbol_definitions" in tools.stdout


def test_agent_cli_reports_safe_failure_without_traceback(monkeypatch: object) -> None:
    monkeypatch.setattr(cli, "_agent_runtime", lambda _: FailingRuntime())  # type: ignore[attr-defined]
    result = runner.invoke(cli.app, ["agent", "ask", "demo", "Where?"])
    assert result.exit_code != 0
    assert "safe agent failure" in result.output
    assert "Traceback" not in result.output


def test_agent_request_preserves_permission_filters() -> None:
    request = cli._agent_request(  # type: ignore[attr-defined]
        "demo", "Question", "qwen-local", ["symbols"], ["symbols.find_symbol_definitions"]
    )
    assert cast(AgentRunRequest, request).allowed_tools == ["symbols.find_symbol_definitions"]
