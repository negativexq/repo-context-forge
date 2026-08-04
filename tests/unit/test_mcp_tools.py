from collections.abc import Callable
from typing import Any

import pytest

from repo_context_forge.core.exceptions import WorkspaceNotFound
from repo_context_forge.mcp_servers.repository.tools import register_repository_tools


class FakeServer:
    def __init__(self) -> None:
        self.tools: dict[str, tuple[Callable[..., Any], str]] = {}

    def tool(
        self, *, name: str, description: str
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(function: Callable[..., Any]) -> Callable[..., Any]:
            self.tools[name] = (function, description)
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
    assert all(description for _, description in server.tools.values())


def test_tools_delegate_and_translate_domain_errors() -> None:
    server = FakeServer()
    register_repository_tools(server, FakeService())  # type: ignore[arg-type]
    assert server.tools["list_workspaces"][0]() == ["repo"]
    assert server.tools["find_files"][0]("repo", "*.py", 10) == ["repo:*.py:10"]
    with pytest.raises(RuntimeError, match="workspace not found"):
        server.tools["get_repository_tree"][0]("missing")
