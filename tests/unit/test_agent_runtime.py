import asyncio
from collections.abc import Iterable
from typing import Self

import pytest

from repo_context_forge.agent.errors import (
    AgentAnswerTooLarge,
    AgentDuplicateToolLoop,
    AgentIterationLimitReached,
    AgentToolCallLimitReached,
    AgentToolRejected,
    AgentUnknownTool,
)
from repo_context_forge.agent.runtime import AgentRuntime
from repo_context_forge.config import AgentConfig, LLMConfig, ModelProviderConfig, ModelsConfig
from repo_context_forge.core.model_registry import ModelRegistry
from repo_context_forge.llm.base import LLMProvider
from repo_context_forge.models.agent import AgentRunRequest
from repo_context_forge.models.llm import (
    ChatMessage,
    ChatRequest,
    ChatResponse,
    ModelHealth,
    ToolCall,
)
from repo_context_forge.models.mcp import MCPToolCallRequest, MCPToolDefinition, MCPToolResult


def _response(*, text: str | None = None, calls: list[ToolCall] | None = None) -> ChatResponse:
    return ChatResponse(
        model="qwen3:4b",
        message=ChatMessage(role="assistant", content=text, tool_calls=calls or []),
        finish_reason="stop" if not calls else "tool_calls",
        duration_ms=1,
    )


class FakeProvider(LLMProvider):
    def __init__(self, responses: Iterable[ChatResponse]) -> None:
        self.responses = iter(responses)
        self.requests: list[ChatRequest] = []
        self.closed = False

    async def health_check(self) -> ModelHealth:
        raise AssertionError

    async def chat(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        return next(self.responses)

    async def close(self) -> None:
        self.closed = True


class FakeManager:
    def __init__(self, *, error_result: bool = False) -> None:
        self.entered = False
        self.stopped = False
        self.calls: list[MCPToolCallRequest] = []
        self.error_result = error_result
        self.tool = MCPToolDefinition(
            server_name="symbols",
            namespace="symbols",
            original_name="find_symbol_definitions",
            qualified_name="symbols.find_symbol_definitions",
            description="Find exact Python definitions.",
            input_schema={
                "type": "object",
                "properties": {
                    "workspace": {"type": "string"},
                    "name": {"type": "string"},
                },
                "required": ["workspace", "name"],
                "additionalProperties": False,
            },
        )

    async def __aenter__(self) -> Self:
        self.entered = True
        return self

    async def __aexit__(self, *args: object) -> None:
        self.stopped = True

    async def discover_tools(self) -> list[MCPToolDefinition]:
        return [self.tool]

    async def call_tool(self, request: MCPToolCallRequest) -> MCPToolResult:
        self.calls.append(request)
        return MCPToolResult(
            qualified_name=request.qualified_name,
            server_name="symbols",
            is_error=self.error_result,
            content=[],
            structured_content={
                "symbols": [
                    {
                        "name": "WidgetRepository",
                        "location": {
                            "relative_path": "src/demo_app/repository.py",
                            "start_line": 4,
                            "end_line": 14,
                        },
                    }
                ]
            },
            duration_ms=2,
            truncated=False,
            raw_content_chars=100,
        )


def _runtime(
    provider: FakeProvider,
    manager: FakeManager,
    config: AgentConfig | None = None,
) -> AgentRuntime:
    model_config = ModelProviderConfig(
        provider="ollama",
        model="qwen3:4b",
        base_url="http://ollama:11434/v1",
        tool_calling=True,
    )
    registry = ModelRegistry(
        ModelsConfig(default="qwen-local", providers={"qwen-local": model_config}),
        LLMConfig(),
        {"ollama": lambda *_: provider},
    )
    return AgentRuntime(
        config or AgentConfig(),
        LLMConfig(),
        {"demo"},
        registry,
        lambda: manager,  # type: ignore[arg-type]
        provider_factory=lambda _: provider,
    )


def _call(arguments: dict[str, object]) -> ToolCall:
    return ToolCall(id="call-1", name="symbols__find_symbol_definitions", arguments=arguments)


def test_direct_answer_closes_lifecycle_without_sources() -> None:
    provider = FakeProvider([_response(text="General answer.")])
    manager = FakeManager()
    answer = asyncio.run(
        _runtime(provider, manager).run(AgentRunRequest(workspace="demo", question="What is code?"))
    )
    assert answer.answer == "General answer."
    assert answer.tool_calls == []
    assert answer.warnings == ["answer has no observed repository source evidence"]
    assert provider.closed and manager.stopped


def test_tool_call_injects_workspace_and_accepts_grounded_answer() -> None:
    provider = FakeProvider(
        [
            _response(calls=[_call({"name": "WidgetRepository"})]),
            _response(
                text=("WidgetRepository is defined here. Source: src/demo_app/repository.py:4-14")
            ),
        ]
    )
    manager = FakeManager()
    answer = asyncio.run(
        _runtime(provider, manager).run(
            AgentRunRequest(workspace="demo", question="Where is WidgetRepository?")
        )
    )
    assert manager.calls[0].arguments["workspace"] == "demo"
    assert answer.tool_calls[0].arguments["workspace"] == "demo"
    assert answer.tool_calls[0].status == "success"
    assert answer.sources[0].relative_path == "src/demo_app/repository.py"
    assert provider.requests[1].messages[-1].role == "tool"
    assert provider.closed and manager.stopped


def test_correct_workspace_is_accepted_and_conflict_rejected() -> None:
    accepted = FakeProvider(
        [
            _response(calls=[_call({"workspace": "demo", "name": "WidgetRepository"})]),
            _response(text="Found."),
        ]
    )
    asyncio.run(
        _runtime(accepted, FakeManager()).run(AgentRunRequest(workspace="demo", question="Find it"))
    )
    conflict_provider = FakeProvider(
        [_response(calls=[_call({"workspace": "other", "name": "WidgetRepository"})])]
    )
    conflict_manager = FakeManager()
    with pytest.raises(AgentToolRejected, match="different workspace"):
        asyncio.run(
            _runtime(conflict_provider, conflict_manager).run(
                AgentRunRequest(workspace="demo", question="Find it")
            )
        )
    assert conflict_manager.calls == []
    assert conflict_provider.closed and conflict_manager.stopped


def test_tool_error_can_recover_and_source_fallback_is_deterministic() -> None:
    provider = FakeProvider(
        [
            _response(calls=[_call({"name": "WidgetRepository"})]),
            _response(text="The attempted lookup failed."),
        ]
    )
    answer = asyncio.run(
        _runtime(provider, FakeManager(error_result=True)).run(
            AgentRunRequest(workspace="demo", question="Find it")
        )
    )
    assert answer.tool_calls[0].status == "error"
    assert "Sources used:" in answer.answer
    assert answer.warnings


def test_duplicate_loop_and_answer_limit_stop_safely() -> None:
    repeated = [_response(calls=[_call({"name": "WidgetRepository"})]) for _ in range(3)]
    with pytest.raises(AgentDuplicateToolLoop):
        asyncio.run(
            _runtime(FakeProvider(repeated), FakeManager()).run(
                AgentRunRequest(workspace="demo", question="Find it")
            )
        )
    with pytest.raises(AgentAnswerTooLarge):
        asyncio.run(
            _runtime(
                FakeProvider([_response(text="too long")]),
                FakeManager(),
                AgentConfig(max_answer_chars=3),
            ).run(AgentRunRequest(workspace="demo", question="Q"))
        )


def test_unknown_workspace_fails_before_provider_or_manager_start() -> None:
    provider = FakeProvider([_response(text="unused")])
    manager = FakeManager()
    with pytest.raises(AgentToolRejected, match="not configured"):
        asyncio.run(
            _runtime(provider, manager).run(AgentRunRequest(workspace="other", question="Q"))
        )
    assert not provider.closed and not manager.entered


def test_tool_without_workspace_is_not_modified() -> None:
    tool = FakeManager().tool.model_copy(
        update={
            "input_schema": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
            }
        }
    )
    arguments = AgentRuntime._workspace_arguments(tool, {"name": "Widget"}, "demo")
    assert arguments == {"name": "Widget"}


def test_per_iteration_limit_and_stop_on_error() -> None:
    too_many = FakeProvider([_response(calls=[_call({"name": str(index)}) for index in range(2)])])
    with pytest.raises(AgentToolCallLimitReached):
        asyncio.run(
            _runtime(
                too_many,
                FakeManager(),
                AgentConfig(max_tool_calls_per_iteration=1),
            ).run(AgentRunRequest(workspace="demo", question="Q"))
        )


def test_multiple_calls_execute_in_response_order_and_preserve_assistant_text() -> None:
    provider = FakeProvider(
        [
            _response(
                text="I will inspect both.",
                calls=[_call({"name": "First"}), _call({"name": "Second"})],
            ),
            _response(text="Finished."),
        ]
    )
    manager = FakeManager()
    answer = asyncio.run(
        _runtime(provider, manager).run(AgentRunRequest(workspace="demo", question="Find both"))
    )
    assert [call.arguments["name"] for call in manager.calls] == ["First", "Second"]
    assert provider.requests[1].messages[-3].content == "I will inspect both."
    assert len(answer.tool_calls) == 2


def test_iteration_cumulative_result_and_unknown_tool_limits() -> None:
    with pytest.raises(AgentIterationLimitReached):
        asyncio.run(
            _runtime(
                FakeProvider([_response(calls=[_call({"name": "Widget"})])]),
                FakeManager(),
                AgentConfig(max_tool_iterations=1),
            ).run(AgentRunRequest(workspace="demo", question="Q"))
        )

    repeated = FakeProvider(
        [
            _response(calls=[_call({"name": "First"})]),
            _response(calls=[_call({"name": "Second"})]),
        ]
    )
    with pytest.raises(AgentToolCallLimitReached, match="cumulative"):
        asyncio.run(
            _runtime(
                repeated,
                FakeManager(),
                AgentConfig(max_tool_result_chars=50, max_total_tool_result_chars=50),
            ).run(AgentRunRequest(workspace="demo", question="Q"))
        )

    unknown = ToolCall(id="unknown", name="unknown__tool", arguments={})
    with pytest.raises(AgentUnknownTool):
        asyncio.run(
            _runtime(FakeProvider([_response(calls=[unknown])]), FakeManager()).run(
                AgentRunRequest(workspace="demo", question="Q")
            )
        )

    failed = FakeProvider([_response(calls=[_call({"name": "Widget"})])])
    with pytest.raises(AgentToolRejected, match="failed tool call"):
        asyncio.run(
            _runtime(
                failed,
                FakeManager(error_result=True),
                AgentConfig(stop_on_tool_error=True),
            ).run(AgentRunRequest(workspace="demo", question="Q"))
        )
