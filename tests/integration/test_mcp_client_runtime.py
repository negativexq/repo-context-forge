import asyncio
import sys
from pathlib import Path

import yaml

from repo_context_forge.agent.tool_policy import AgentToolPolicy
from repo_context_forge.config import load_config
from repo_context_forge.core.factories import create_mcp_client_manager, create_tool_registry
from repo_context_forge.models.agent import AgentRunRequest
from repo_context_forge.models.mcp import MCPToolCallRequest


def test_real_repository_search_and_symbol_servers(tmp_path: Path) -> None:
    fixture_root = Path("examples/demo-repository").resolve()
    config_path = tmp_path / "mcp-integration.yaml"
    server_modules = {
        "repository": ("repository", "repo_context_forge.mcp_servers.repository.server"),
        "search": ("search", "repo_context_forge.mcp_servers.code_search.server"),
        "symbols": ("symbols", "repo_context_forge.mcp_servers.symbols.server"),
        "dependencies": (
            "dependencies",
            "repo_context_forge.mcp_servers.dependencies.server",
        ),
        "git": ("git", "repo_context_forge.mcp_servers.git.server"),
        "context": ("context", "repo_context_forge.mcp_servers.context.server"),
    }
    servers = {
        name: {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-m", module, "--config", str(config_path)],
            "enabled": True,
            "namespace": namespace,
            "allowed_tools": ["*"],
        }
        for name, (namespace, module) in server_modules.items()
    }
    config_path.write_text(
        yaml.safe_dump(
            {
                "workspaces": {"demo": {"path": str(fixture_root)}},
                "context": {"output_root": str(tmp_path / "context-output")},
                "mcp": {
                    "startup_timeout_seconds": 20,
                    "shutdown_timeout_seconds": 10,
                    "servers": servers,
                },
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    async def scenario() -> None:
        config = load_config(config_path)
        manager = create_mcp_client_manager(config)
        async with manager:
            tools = await manager.discover_tools()
            assert len(tools) == 40
            assert {tool.namespace for tool in tools} == {
                "repository",
                "search",
                "symbols",
                "dependencies",
                "git",
                "context",
            }
            repository_tree = next(
                tool for tool in tools if tool.qualified_name == "repository.get_repository_tree"
            )
            repository_tools = [tool for tool in tools if tool.namespace == "repository"]
            assert len(repository_tools) == 6
            assert all("read-only" in tool.description.lower() for tool in repository_tools)
            assert all(
                "no external network access" in tool.description.lower()
                for tool in repository_tools
            )
            tree_properties = repository_tree.input_schema["properties"]
            assert "depth 1" in tree_properties["max_depth"]["description"]
            assert "truncated" in tree_properties["max_entries"]["description"]
            llm_tools = create_tool_registry(config, tools).to_llm_tool_definitions()
            assert len(llm_tools) == 40
            llm_tree = next(
                tool for tool in llm_tools if tool.name == "repository__get_repository_tree"
            )
            llm_repository = {
                tool.name: tool for tool in llm_tools if tool.name.startswith("repository__")
            }
            assert {tool.description for tool in repository_tools} == {
                tool.description for tool in llm_repository.values()
            }
            assert llm_tree.input_schema == repository_tree.input_schema
            agent_tools = AgentToolPolicy().filter(
                tools, AgentRunRequest(workspace="demo", question="Inspect the repository")
            )
            assert len(agent_tools) == 38
            workspaces = await manager.call_tool(
                MCPToolCallRequest(qualified_name="repository.list_workspaces", arguments={})
            )
            assert workspaces.is_error is False
            assert "demo" in str(workspaces.model_dump())

            search = await manager.call_tool(
                MCPToolCallRequest(
                    qualified_name="search.search_text",
                    arguments={"workspace": "demo", "query": "WidgetRepository"},
                )
            )
            assert search.is_error is False
            assert "service.py" in str(search.model_dump())

            symbols = await manager.call_tool(
                MCPToolCallRequest(
                    qualified_name="symbols.find_symbol_definitions",
                    arguments={"workspace": "demo", "name": "WidgetRepository"},
                )
            )
            assert symbols.is_error is False
            assert "repository.py" in str(symbols.model_dump())
        assert all(connection.status == "stopped" for connection in manager._connections.values())

    asyncio.run(asyncio.wait_for(scenario(), timeout=60))
