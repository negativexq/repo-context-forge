import asyncio
import shutil
import sys
from collections.abc import Iterable
from pathlib import Path

import yaml

from repo_context_forge.agent.runtime import AgentRuntime
from repo_context_forge.config import load_config
from repo_context_forge.core.factories import create_mcp_client_manager, create_model_registry
from repo_context_forge.llm.base import LLMProvider
from repo_context_forge.models.agent import AgentRunRequest
from repo_context_forge.models.llm import (
    ChatMessage,
    ChatRequest,
    ChatResponse,
    ModelHealth,
    ToolCall,
)


class FakeProvider(LLMProvider):
    def __init__(self, responses: Iterable[ChatResponse]) -> None:
        self._responses = iter(responses)
        self.closed = False

    async def health_check(self) -> ModelHealth:
        raise AssertionError

    async def chat(self, request: ChatRequest) -> ChatResponse:
        return next(self._responses)

    async def close(self) -> None:
        self.closed = True


def test_real_symbol_server_agent_flow_is_grounded_and_closes(tmp_path: Path) -> None:
    fixture_root = tmp_path / "demo-repository"
    shutil.copytree(Path("examples/demo-repository").resolve(), fixture_root)
    (fixture_root / ".env").write_text("DEMO_SECRET=not-read\n", encoding="utf-8")
    config_path = tmp_path / "agent-integration.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "workspaces": {"demo": {"path": str(fixture_root)}},
                "models": {
                    "default": "fake-local",
                    "providers": {
                        "fake-local": {
                            "provider": "ollama",
                            "model": "fake",
                            "base_url": "http://ollama:11434/v1",
                            "tool_calling": True,
                        }
                    },
                },
                "mcp": {
                    "startup_timeout_seconds": 20,
                    "shutdown_timeout_seconds": 10,
                    "servers": {
                        name: {
                            "command": sys.executable,
                            "args": [
                                "-m",
                                module,
                                "--config",
                                str(config_path),
                            ],
                            "namespace": namespace,
                            "allowed_tools": ["*"],
                        }
                        for name, namespace, module in [
                            (
                                "repository",
                                "repository",
                                "repo_context_forge.mcp_servers.repository.server",
                            ),
                            (
                                "search",
                                "search",
                                "repo_context_forge.mcp_servers.code_search.server",
                            ),
                            (
                                "symbols",
                                "symbols",
                                "repo_context_forge.mcp_servers.symbols.server",
                            ),
                        ]
                    },
                },
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    config = load_config(config_path)
    provider = FakeProvider(
        [
            ChatResponse(
                model="fake",
                message=ChatMessage(
                    role="assistant",
                    tool_calls=[
                        ToolCall(
                            id="call-1",
                            name="symbols__find_symbol_definitions",
                            arguments={"name": "WidgetRepository"},
                        )
                    ],
                ),
                duration_ms=1,
            ),
            ChatResponse(
                model="fake",
                message=ChatMessage(
                    role="assistant",
                    content=(
                        "WidgetRepository is defined in the repository module. "
                        "Source: src/demo_app/repository.py:4-14"
                    ),
                ),
                duration_ms=1,
            ),
        ]
    )
    managers = []

    def manager_factory():  # type: ignore[no-untyped-def]
        manager = create_mcp_client_manager(config)
        managers.append(manager)
        return manager

    runtime = AgentRuntime(
        config.agent,
        config.llm,
        {"demo"},
        create_model_registry(config),
        manager_factory,
        provider_factory=lambda _: provider,
    )

    async def scenario() -> None:
        answer = await runtime.run(
            AgentRunRequest(
                workspace="demo",
                question="Where is WidgetRepository defined?",
                allowed_tools=["symbols.find_symbol_definitions"],
            )
        )
        assert answer.tool_calls[0].qualified_tool_name == "symbols.find_symbol_definitions"
        assert answer.tool_calls[0].arguments["workspace"] == "demo"
        assert answer.sources[0].relative_path == "src/demo_app/repository.py"
        assert answer.sources[0].start_line == 4
        assert answer.sources[0].end_line == 14

    asyncio.run(asyncio.wait_for(scenario(), timeout=60))
    assert provider.closed
    assert managers
    assert all(
        connection.status == "stopped"
        for manager in managers
        for connection in manager._connections.values()
    )


def test_real_search_and_denied_read_results_are_safely_returned(tmp_path: Path) -> None:
    fixture_root = tmp_path / "demo"
    shutil.copytree(Path("examples/demo-repository").resolve(), fixture_root)
    (fixture_root / ".env").write_text("DEMO_SECRET=must-not-leak\n", encoding="utf-8")
    config_path = tmp_path / "config.yaml"
    server_modules = {
        "repository": ("repository", "repo_context_forge.mcp_servers.repository.server"),
        "search": ("search", "repo_context_forge.mcp_servers.code_search.server"),
    }
    config_path.write_text(
        yaml.safe_dump(
            {
                "workspaces": {"demo": {"path": str(fixture_root)}},
                "models": {
                    "default": "fake-local",
                    "providers": {
                        "fake-local": {
                            "provider": "ollama",
                            "model": "fake",
                            "base_url": "http://ollama:11434/v1",
                            "tool_calling": True,
                        }
                    },
                },
                "mcp": {
                    "servers": {
                        name: {
                            "command": sys.executable,
                            "args": ["-m", module, "--config", str(config_path)],
                            "namespace": namespace,
                        }
                        for name, (namespace, module) in server_modules.items()
                    }
                },
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    config = load_config(config_path)

    async def run_with(responses: list[ChatResponse], tool: str):
        provider = FakeProvider(responses)
        managers = []

        def manager_factory():  # type: ignore[no-untyped-def]
            manager = create_mcp_client_manager(config)
            managers.append(manager)
            return manager

        runtime = AgentRuntime(
            config.agent,
            config.llm,
            {"demo"},
            create_model_registry(config),
            manager_factory,
            provider_factory=lambda _: provider,
        )
        answer = await runtime.run(
            AgentRunRequest(workspace="demo", question="Inspect safely", allowed_tools=[tool])
        )
        assert all(
            connection.status == "stopped"
            for manager in managers
            for connection in manager._connections.values()
        )
        return answer

    search_answer = asyncio.run(
        asyncio.wait_for(
            run_with(
                [
                    ChatResponse(
                        model="fake",
                        message=ChatMessage(
                            role="assistant",
                            tool_calls=[
                                ToolCall(
                                    id="search",
                                    name="search__search_text",
                                    arguments={"query": "WidgetRepository"},
                                )
                            ],
                        ),
                        duration_ms=1,
                    ),
                    ChatResponse(
                        model="fake",
                        message=ChatMessage(
                            role="assistant",
                            content="The import is here. Source: src/demo_app/service.py:5",
                        ),
                        duration_ms=1,
                    ),
                ],
                "search.search_text",
            ),
            timeout=60,
        )
    )
    assert search_answer.sources[0].relative_path == "src/demo_app/service.py"

    denied_answer = asyncio.run(
        asyncio.wait_for(
            run_with(
                [
                    ChatResponse(
                        model="fake",
                        message=ChatMessage(
                            role="assistant",
                            tool_calls=[
                                ToolCall(
                                    id="denied",
                                    name="repository__read_file_range",
                                    arguments={
                                        "relative_path": ".env",
                                        "start_line": 1,
                                        "end_line": 1,
                                    },
                                )
                            ],
                        ),
                        duration_ms=1,
                    ),
                    ChatResponse(
                        model="fake",
                        message=ChatMessage(
                            role="assistant", content="The denied file was not read."
                        ),
                        duration_ms=1,
                    ),
                ],
                "repository.read_file_range",
            ),
            timeout=60,
        )
    )
    assert denied_answer.tool_calls[0].status == "error"
    assert "must-not-leak" not in denied_answer.answer
