import asyncio
import inspect
import json
from collections.abc import Callable
from typing import Any

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from repo_context_forge.config import LLMConfig
from repo_context_forge.core.exceptions import WorkspaceNotFound
from repo_context_forge.core.tool_registry import ToolRegistry
from repo_context_forge.mcp_client.schemas import create_tool_definition
from repo_context_forge.mcp_servers.repository.tools import register_repository_tools


class FakeServer:
    def __init__(self) -> None:
        self.tools: dict[str, tuple[Callable[..., Any], str, ToolAnnotations | None]] = {}

    def tool(
        self, *, name: str, description: str, annotations: ToolAnnotations | None = None
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(function: Callable[..., Any]) -> Callable[..., Any]:
            self.tools[name] = (function, description, annotations)
            return function

        return decorator


class FakeService:
    def list_workspaces(self) -> list[str]:
        return ["repo"]

    def get_repository_tree(self, workspace: str, **kwargs: object) -> str:
        if workspace == "missing":
            raise WorkspaceNotFound("workspace not found: missing")
        return "tree"

    def find_files(self, workspace: str, pattern: str, limit: int) -> list[str]:
        return [f"{workspace}:{pattern}:{limit}"]

    def read_file(self, workspace: str, relative_path: str, max_chars: int) -> str:
        return f"{workspace}:{relative_path}:{max_chars}"

    def read_file_range(
        self, workspace: str, relative_path: str, start_line: int, end_line: int
    ) -> str:
        return f"{workspace}:{relative_path}:{start_line}-{end_line}"

    def get_file_metadata(self, workspace: str, relative_path: str) -> str:
        return f"{workspace}:{relative_path}"


def test_all_repository_tools_are_registered_and_described() -> None:
    server = FakeServer()
    register_repository_tools(server, FakeService())  # type: ignore[arg-type]
    assert set(server.tools) == {
        "list_workspaces",
        "get_repository_tree",
        "find_files",
        "read_file",
        "read_file_range",
        "get_file_metadata",
    }
    assert all(description for _, description, _ in server.tools.values())
    assert list(inspect.signature(server.tools["list_workspaces"][0]).parameters) == []
    expected_parameters = {
        "get_repository_tree": ["workspace", "max_depth", "max_entries"],
        "find_files": ["workspace", "pattern", "limit"],
        "read_file": ["workspace", "relative_path", "max_chars"],
        "read_file_range": ["workspace", "relative_path", "start_line", "end_line"],
        "get_file_metadata": ["workspace", "relative_path"],
    }
    for name, parameters in expected_parameters.items():
        assert list(inspect.signature(server.tools[name][0]).parameters) == parameters


def test_tools_delegate_and_translate_domain_errors() -> None:
    server = FakeServer()
    register_repository_tools(server, FakeService())  # type: ignore[arg-type]
    assert server.tools["list_workspaces"][0]() == ["repo"]
    assert server.tools["find_files"][0]("repo", "*.py", 10) == ["repo:*.py:10"]
    with pytest.raises(RuntimeError, match="workspace not found"):
        server.tools["get_repository_tree"][0]("missing")


def test_repository_tool_descriptions_are_behaviorally_specific() -> None:
    server = FakeServer()
    register_repository_tools(server, FakeService())  # type: ignore[arg-type]
    descriptions = {name: value[1].lower() for name, value in server.tools.items()}
    assert "no-argument" in descriptions["list_workspaces"]
    assert "does not scan" in descriptions["list_workspaces"]
    assert "depth 1" in descriptions["get_repository_tree"]
    assert "max_entries" in descriptions["get_repository_tree"]
    assert "file contents are never read" in descriptions["get_repository_tree"]
    assert "never file contents" in descriptions["find_files"]
    assert "search.search_text" in descriptions["find_files"]
    assert "absolute paths" in descriptions["read_file"]
    assert "oversized" in descriptions["read_file"]
    assert "one-indexed" in descriptions["read_file_range"]
    assert "end beyond eof" in descriptions["read_file_range"]
    assert "without reading full file content" in descriptions["get_file_metadata"]
    assert "neither filename search nor content search" in descriptions["get_file_metadata"]


def test_fastmcp_schema_annotations_and_llm_conversion_preserve_guidance() -> None:
    server = FastMCP("repository-metadata-test")
    register_repository_tools(server, FakeService())  # type: ignore[arg-type]
    sdk_tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    assert set(sdk_tools) == set(FakeServer().tools) | {
        "list_workspaces",
        "get_repository_tree",
        "find_files",
        "read_file",
        "read_file_range",
        "get_file_metadata",
    }
    expected_parameters = {
        "get_repository_tree": {"workspace", "max_depth", "max_entries"},
        "find_files": {"workspace", "pattern", "limit"},
        "read_file": {"workspace", "relative_path", "max_chars"},
        "read_file_range": {"workspace", "relative_path", "start_line", "end_line"},
        "get_file_metadata": {"workspace", "relative_path"},
    }
    for name, parameters in expected_parameters.items():
        properties = sdk_tools[name].inputSchema["properties"]
        assert set(properties) == parameters
        assert all(properties[parameter].get("description") for parameter in parameters)
        assert "configured workspace" in properties["workspace"]["description"].lower()
        assert "not a filesystem path" in properties["workspace"]["description"].lower()
        json.dumps(sdk_tools[name].inputSchema)
    tree_properties = sdk_tools["get_repository_tree"].inputSchema["properties"]
    assert "depth 1" in tree_properties["max_depth"]["description"]
    assert "truncated" in tree_properties["max_entries"]["description"]
    range_properties = sdk_tools["read_file_range"].inputSchema["properties"]
    assert "one-indexed" in range_properties["start_line"]["description"]
    assert "inclusive" in range_properties["end_line"]["description"]

    for tool in sdk_tools.values():
        assert tool.annotations is not None
        assert tool.annotations.readOnlyHint is True
        assert tool.annotations.destructiveHint is False
        assert tool.annotations.idempotentHint is True
        assert tool.annotations.openWorldHint is False

    discovered = [
        create_tool_definition(
            server_name="repository",
            namespace="repository",
            name=tool.name,
            description=tool.description,
            input_schema=tool.inputSchema,
            max_schema_chars=100_000,
        )
        for tool in sdk_tools.values()
    ]
    registry = ToolRegistry(discovered, LLMConfig())
    llm_tools = {tool.name: tool for tool in registry.to_llm_tool_definitions()}
    assert len(llm_tools) == 6
    assert "repository__get_repository_tree" in llm_tools
    assert (
        llm_tools["repository__get_repository_tree"].input_schema["properties"]["max_depth"][
            "description"
        ]
        == tree_properties["max_depth"]["description"]
    )
