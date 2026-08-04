"""FastMCP adapters for read-only Git intelligence."""

from collections.abc import Callable

from mcp.server.fastmcp import FastMCP

from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.core.git_analysis import GitAnalysisService
from repo_context_forge.models import (
    GitChangedFile,
    GitCommitList,
    GitFileHistoryEntry,
    GitRepositoryState,
    GitRevisionComparison,
    GitStatusResult,
    PythonSymbol,
)


def _safe[T](operation: Callable[[], T]) -> T:
    try:
        return operation()
    except RepositoryContextForgeError as exc:
        raise RuntimeError(str(exc)) from None


def register_git_tools(server: FastMCP, service: GitAnalysisService) -> None:
    @server.tool(
        name="get_repository_state",
        description=(
            "Return the active branch, HEAD revision, and dirty-state metadata for one local Git "
            "repository using read-only operations."
        ),
    )
    def get_repository_state(workspace: str) -> GitRepositoryState:
        return _safe(lambda: service.get_repository_state(workspace))

    @server.tool(
        name="get_git_status",
        description=(
            "Return staged, unstaged, and optionally untracked repository-relative changes. "
            "This operation is read-only."
        ),
    )
    def get_git_status(workspace: str, include_untracked: bool = True) -> GitStatusResult:
        return _safe(lambda: service.get_status(workspace, include_untracked=include_untracked))

    @server.tool(
        name="get_recent_commits",
        description=(
            "Return bounded recent commit metadata without complete patches or commit bodies. "
            "This operation is read-only."
        ),
    )
    def get_recent_commits(workspace: str, limit: int = 20) -> GitCommitList:
        return _safe(lambda: service.get_recent_commits(workspace, limit=limit))

    @server.tool(
        name="get_changed_files",
        description=(
            "List files changed by one commit relative to a selected parent without returning "
            "file content or full diffs."
        ),
    )
    def get_changed_files(
        workspace: str, revision: str = "HEAD", parent: int = 1, max_results: int = 500
    ) -> list[GitChangedFile]:
        return _safe(
            lambda: service.get_changed_files(
                workspace, revision=revision, parent=parent, max_results=max_results
            )
        )

    @server.tool(
        name="compare_revisions",
        description=(
            "Compare two validated Git revisions and return read-only changed-file metadata "
            "without full file diffs."
        ),
    )
    def compare_revisions(
        workspace: str, base_revision: str, target_revision: str, max_results: int = 1_000
    ) -> GitRevisionComparison:
        return _safe(
            lambda: service.compare_revisions(
                workspace, base_revision, target_revision, max_results=max_results
            )
        )

    @server.tool(
        name="get_file_history",
        description=(
            "Return bounded read-only commit history for one validated repository file, "
            "optionally following renames."
        ),
    )
    def get_file_history(
        workspace: str, relative_path: str, limit: int = 20, follow_renames: bool = True
    ) -> list[GitFileHistoryEntry]:
        return _safe(
            lambda: service.get_file_history(
                workspace, relative_path, limit=limit, follow_renames=follow_renames
            )
        )

    @server.tool(
        name="get_recently_changed_symbols",
        description=(
            "Identify current Python symbols overlapping changed target lines between two "
            "revisions using read-only Git diff metadata and static AST analysis."
        ),
    )
    def get_recently_changed_symbols(
        workspace: str,
        base_revision: str = "HEAD~1",
        target_revision: str = "HEAD",
        max_results: int = 300,
    ) -> list[PythonSymbol]:
        return _safe(
            lambda: service.get_recently_changed_symbols(
                workspace,
                base_revision=base_revision,
                target_revision=target_revision,
                max_results=max_results,
            )
        )
