"""FastMCP adapter functions for repository operations."""

from collections.abc import Callable

from mcp.server.fastmcp import FastMCP

from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.core.repository import RepositoryService
from repo_context_forge.models import (
    FileContent,
    FileInfo,
    RepositoryTree,
    Workspace,
)


def _call_safely[T](operation: Callable[[], T]) -> T:
    try:
        return operation()
    except RepositoryContextForgeError as exc:
        raise RuntimeError(str(exc)) from None


def register_repository_tools(server: FastMCP, service: RepositoryService) -> None:
    """Register repository tools on a supplied FastMCP instance."""

    @server.tool(
        name="list_workspaces",
        description=(
            "List the local repositories currently available for inspection. "
            "Call this before repository-specific tools when the workspace name is unknown."
        ),
    )
    def list_workspaces() -> list[Workspace]:
        return _call_safely(service.list_workspaces)

    @server.tool(
        name="get_repository_tree",
        description=(
            "Return a bounded directory and file map for one repository. Use this to understand "
            "repository structure before selecting files. Do not use it to retrieve file contents."
        ),
    )
    def get_repository_tree(
        workspace: str, max_depth: int | None = None, max_entries: int | None = None
    ) -> RepositoryTree:
        return _call_safely(
            lambda: service.get_repository_tree(
                workspace, max_depth=max_depth, max_entries=max_entries
            )
        )

    @server.tool(
        name="find_files",
        description=(
            "Find repository files by glob pattern. Use this when filenames, extensions or "
            "approximate locations are known."
        ),
    )
    def find_files(workspace: str, pattern: str, limit: int = 200) -> list[FileInfo]:
        return _call_safely(lambda: service.find_files(workspace, pattern, limit))

    @server.tool(
        name="read_file",
        description=(
            "Read a bounded amount of one UTF-8 text file. Large, binary, denied or "
            "out-of-workspace files are rejected."
        ),
    )
    def read_file(workspace: str, relative_path: str, max_chars: int = 30_000) -> FileContent:
        return _call_safely(lambda: service.read_file(workspace, relative_path, max_chars))

    @server.tool(
        name="read_file_range",
        description=(
            "Read a specific one-indexed line range from a UTF-8 text file. Prefer this over "
            "reading a whole file when the relevant location is already known."
        ),
    )
    def read_file_range(
        workspace: str, relative_path: str, start_line: int, end_line: int
    ) -> FileContent:
        return _call_safely(
            lambda: service.read_file_range(workspace, relative_path, start_line, end_line)
        )

    @server.tool(
        name="get_file_metadata",
        description="Return metadata for one repository file without reading its full contents.",
    )
    def get_file_metadata(workspace: str, relative_path: str) -> FileInfo:
        return _call_safely(lambda: service.get_file_metadata(workspace, relative_path))
