"""FastMCP adapter functions for repository operations."""

from collections.abc import Callable
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.core.repository import RepositoryService
from repo_context_forge.models import (
    FileContent,
    FileInfo,
    RepositoryTree,
    Workspace,
)

WorkspaceName = Annotated[
    str,
    Field(
        description=(
            "Name of an explicitly configured workspace returned by list_workspaces; this is "
            "an identifier, not a filesystem path."
        )
    ),
]
RelativePath = Annotated[
    str,
    Field(
        description=(
            "UTF-8 file path relative to the selected workspace root. Absolute paths and parent "
            "traversal are rejected."
        )
    ),
]
MaxDepth = Annotated[
    int | None,
    Field(
        description=(
            "Maximum repository-relative tree depth; root-level entries have depth 1. Uses the "
            "configured default when omitted."
        )
    ),
]
MaxEntries = Annotated[
    int | None,
    Field(
        description=(
            "Maximum number of tree entries returned. When this limit stops traversal, the "
            "RepositoryTree truncated field is true. Uses the configured default when omitted."
        )
    ),
]
FilePattern = Annotated[
    str,
    Field(
        description=(
            "Glob matched against allowed repository files. Patterns without '/' match any path "
            "component; patterns containing '/' match repository-relative paths."
        )
    ),
]
FileLimit = Annotated[
    int,
    Field(description="Positive maximum number of matching FileInfo records returned."),
]
MaxChars = Annotated[
    int,
    Field(
        description=(
            "Positive maximum number of decoded characters returned. This does not override the "
            "configured file-size security limit checked before decoding and truncation."
        )
    ),
]
StartLine = Annotated[
    int,
    Field(description="First source line to return; line numbers are one-indexed and inclusive."),
]
EndLine = Annotated[
    int,
    Field(description="Last requested source line; line numbers are one-indexed and inclusive."),
]


def _call_safely[T](operation: Callable[[], T]) -> T:
    try:
        return operation()
    except RepositoryContextForgeError as exc:
        raise RuntimeError(str(exc)) from None


def _read_only_annotations() -> ToolAnnotations:
    return ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )


def register_repository_tools(server: FastMCP, service: RepositoryService) -> None:
    """Register repository tools on a supplied FastMCP instance."""

    @server.tool(
        name="list_workspaces",
        description=(
            "Return Workspace records for explicitly configured workspace names, including their "
            "resolved root metadata. Call this no-argument tool when the workspace identifier "
            "required by other repository tools is unknown. It does not scan the host filesystem "
            "and does not read or return repository contents."
        ),
        annotations=_read_only_annotations(),
    )
    def list_workspaces() -> list[Workspace]:
        return _call_safely(service.list_workspaces)

    @server.tool(
        name="get_repository_tree",
        description=(
            "Return a deterministic RepositoryTree metadata map for a configured workspace name, "
            "not a filesystem path. Root entries have depth 1. Positive max_depth and max_entries "
            "override configured defaults; max_entries sets truncated=true when it stops "
            "traversal, "
            "while reaching max_depth alone does not. Denied paths and unsafe symlink targets are "
            "omitted, and file contents are never read. Prefer find_files when a filename or glob "
            "is known; use read_file or read_file_range to retrieve content."
        ),
        annotations=_read_only_annotations(),
    )
    def get_repository_tree(
        workspace: WorkspaceName, max_depth: MaxDepth = None, max_entries: MaxEntries = None
    ) -> RepositoryTree:
        return _call_safely(
            lambda: service.get_repository_tree(
                workspace, max_depth=max_depth, max_entries=max_entries
            )
        )

    @server.tool(
        name="find_files",
        description=(
            "Search allowed file names and repository-relative paths, never file contents, within "
            "a configured workspace. Patterns without '/' (for example '*.py') match any path "
            "component; patterns containing '/' are path-oriented. Returns up to the positive "
            "limit as deterministic, alphabetically ordered FileInfo records. Denied paths and "
            "unsafe symlink targets are excluded; an empty list means no allowed file matched. "
            "Use search.search_text for content search."
        ),
        annotations=_read_only_annotations(),
    )
    def find_files(
        workspace: WorkspaceName, pattern: FilePattern, limit: FileLimit = 200
    ) -> list[FileInfo]:
        return _call_safely(lambda: service.find_files(workspace, pattern, limit))

    @server.tool(
        name="read_file",
        description=(
            "Read one repository-relative UTF-8 text file and return FileContent with actual "
            "returned line metadata. Absolute paths, traversal, denied paths, external symlinks, "
            "directories, binary files, and oversized files are rejected. The configured byte-size "
            "limit is checked before positive max_chars truncation; truncated=true means only a "
            "prefix was returned. Prefer read_file_range when exact source lines are known."
        ),
        annotations=_read_only_annotations(),
    )
    def read_file(
        workspace: WorkspaceName, relative_path: RelativePath, max_chars: MaxChars = 30_000
    ) -> FileContent:
        return _call_safely(lambda: service.read_file(workspace, relative_path, max_chars))

    @server.tool(
        name="read_file_range",
        description=(
            "Read an inclusive, one-indexed source range from one repository-relative UTF-8 file "
            "under the same path, symlink, deny, binary, directory, and size restrictions as "
            "read_file. start_line must be at least 1 and end_line must be at or after it. Returns "
            "available lines; an end beyond EOF returns through EOF with truncated=true, while a "
            "start beyond a non-empty file raises an error. For an empty file, only start_line=1 "
            "is valid and the result has end_line=0 and truncated=true. Prefer this tool when "
            "search or "
            "symbol results already provide line numbers."
        ),
        annotations=_read_only_annotations(),
    )
    def read_file_range(
        workspace: WorkspaceName,
        relative_path: RelativePath,
        start_line: StartLine,
        end_line: EndLine,
    ) -> FileContent:
        return _call_safely(
            lambda: service.read_file_range(workspace, relative_path, start_line, end_line)
        )

    @server.tool(
        name="get_file_metadata",
        description=(
            "Return FileInfo metadata for one known repository-relative file or directory without "
            "reading full file content. The record contains workspace, relative_path, name, "
            "suffix, "
            "size_bytes, and is_directory. Denied, escaping, unsafe, missing, or unsupported paths "
            "fail. Use this before deciding whether to read a known path; it is neither filename "
            "search nor content search."
        ),
        annotations=_read_only_annotations(),
    )
    def get_file_metadata(workspace: WorkspaceName, relative_path: RelativePath) -> FileInfo:
        return _call_safely(lambda: service.get_file_metadata(workspace, relative_path))
