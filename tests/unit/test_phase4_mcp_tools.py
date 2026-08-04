"""Phase 4 MCP adapter registration and error translation."""

from collections.abc import Callable
from typing import Any

import pytest

from repo_context_forge.core.exceptions import InvalidGitRevision
from repo_context_forge.mcp_servers.dependencies.tools import register_dependency_tools
from repo_context_forge.mcp_servers.git.tools import register_git_tools
from repo_context_forge.models import (
    DependencyInventory,
    GitRepositoryState,
    InternalDependencyGraph,
)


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


class FakeDependencies:
    def get_external_dependencies(self, workspace: str, **kwargs: object) -> DependencyInventory:
        return DependencyInventory(workspace=workspace)

    def get_internal_dependency_graph(
        self, workspace: str, **kwargs: object
    ) -> InternalDependencyGraph:
        return InternalDependencyGraph(workspace=workspace)

    def find_dependency_cycles(self, workspace: str, **kwargs: object) -> list[object]:
        return []

    def find_external_integrations(self, workspace: str, **kwargs: object) -> list[object]:
        return []

    def get_module_dependencies(self, workspace: str, module_or_path: str) -> object:
        return {"workspace": workspace, "module": module_or_path, "incoming": [], "outgoing": []}

    def find_dependency_usage(
        self, workspace: str, dependency_name: str, **kwargs: object
    ) -> object:
        return {"declarations": [], "usages": {"query": dependency_name, "matches": []}}


class FakeGit:
    def get_repository_state(self, workspace: str) -> GitRepositoryState:
        return GitRepositoryState(
            workspace=workspace,
            is_git_repository=True,
            branch="main",
            head_commit="abc",
            is_dirty=False,
            detached_head=False,
        )

    def get_status(self, workspace: str, **kwargs: object) -> object:
        return {"state": self.get_repository_state(workspace), "files": []}

    def get_recent_commits(self, workspace: str, **kwargs: object) -> object:
        return {"workspace": workspace, "commits": [], "truncated": False}

    def get_changed_files(self, workspace: str, **kwargs: object) -> list[object]:
        return []

    def compare_revisions(
        self, workspace: str, base_revision: str, target_revision: str, **kwargs: object
    ) -> object:
        if base_revision == "bad":
            raise InvalidGitRevision("Git revision cannot be resolved")
        return {
            "workspace": workspace,
            "base_revision": base_revision,
            "target_revision": target_revision,
            "files": [],
            "truncated": False,
        }

    def get_file_history(
        self, workspace: str, relative_path: str, **kwargs: object
    ) -> list[object]:
        return []

    def get_recently_changed_symbols(self, workspace: str, **kwargs: object) -> list[object]:
        return []


def test_dependency_tools_registered_and_delegate() -> None:
    server = FakeServer()
    register_dependency_tools(server, FakeDependencies())  # type: ignore[arg-type]
    assert set(server.tools) == {
        "get_external_dependencies",
        "get_internal_dependency_graph",
        "find_dependency_cycles",
        "find_external_integrations",
        "get_module_dependencies",
        "find_dependency_usage",
    }
    assert all(len(description) > 30 for _, description in server.tools.values())
    result = server.tools["get_external_dependencies"][0]("repo")
    assert result.model_dump(mode="json")["workspace"] == "repo"


def test_git_tools_are_read_only_and_translate_errors() -> None:
    server = FakeServer()
    register_git_tools(server, FakeGit())  # type: ignore[arg-type]
    assert set(server.tools) == {
        "get_repository_state",
        "get_git_status",
        "get_recent_commits",
        "get_changed_files",
        "compare_revisions",
        "get_file_history",
        "get_recently_changed_symbols",
    }
    assert not set(server.tools) & {"commit", "checkout", "reset", "clean", "push"}
    assert all(
        "read-only" in description or "without" in description
        for _, description in server.tools.values()
    )
    with pytest.raises(RuntimeError, match="cannot be resolved"):
        server.tools["compare_revisions"][0]("repo", "bad", "HEAD")
