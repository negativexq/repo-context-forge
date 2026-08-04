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
            "Read-only and side effect free. Lists Workspace records for explicitly configured "
            "local workspaces; each name is an identifier accepted by the other Repository MCP "
            "tools. This no-argument tool does not scan the host filesystem or read repository "
            "contents. It performs no external network access and requires no separate "
            "authentication. Use it when the workspace identifier is unknown."
        ),
        annotations=_read_only_annotations(),
    )
    def list_workspaces() -> list[Workspace]:
        return _call_safely(service.list_workspaces)

    @server.tool(
        name="get_repository_tree",
        description=(
            "Read-only and side effect free. Returns a deterministic RepositoryTree containing "
            "metadata only for one explicitly configured workspace; workspace is a configured "
            "name, not a filesystem path. max_depth limits repository-relative traversal with "
            "root-level entries at depth 1, and max_entries limits returned entries. Omitted "
            "limits use configured defaults. If max_entries stops traversal, truncated=true; "
            "max_depth pruning alone does not set truncated. Denied paths and unsafe external "
            "symlink targets are omitted, and file contents are never read. It performs no "
            "external network access and requires no separate authentication. Use find_files for "
            "a known filename or glob, and read_file or read_file_range for content."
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
            "Read-only and side effect free. Recursively finds allowed files by filename or "
            "repository-relative glob, never by file content, in an explicitly configured "
            "workspace. workspace is a configured name. A pattern without '/' (for example "
            "'*.py') is matched case-sensitively against every path component; a pattern with '/' "
            "is matched case-sensitively against the repository-relative path. Hidden files are "
            "included unless denied, and .gitignore is not consulted. Symlink directories are not "
            "followed. limit defaults to 200 and bounds deterministic alphabetically ordered "
            "FileInfo matches. Denied paths and unsafe external symlink targets are excluded; an "
            "empty list means no allowed path matched. It performs no external network access and "
            "requires no separate authentication. Use search.search_text or search.search_regex "
            "for content search."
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
            "Read-only and side effect free. Reads one UTF-8 text file from an explicitly "
            "configured workspace. workspace is a configured name, and relative_path must remain "
            "relative to its repository root; absolute paths and parent traversal are rejected. "
            "Directories, denied paths, unsafe external symlinks, binary or non-UTF-8 files, and "
            "files exceeding the configured security-size limit are rejected. That byte-size "
            "check occurs before max_chars truncation. max_chars defaults to 30000 decoded "
            "characters; truncated=true means only a prefix was returned because of max_chars, "
            "and line metadata describes the returned content. It performs no external network "
            "access and requires no separate authentication. Prefer read_file_range when exact "
            "source lines are known."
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
            "Read-only and side effect free. Reads an inclusive, one-indexed line range from a "
            "repository-relative UTF-8 text file in an explicitly configured workspace. workspace "
            "is a configured name; start_line must be at least 1 and end_line must be greater than "
            "or equal to start_line. An end beyond EOF returns available lines through EOF with "
            "truncated=true; a start beyond a non-empty file raises an error. For an empty file, "
            "only start_line=1 is valid, returning empty content with start_line=1, end_line=0, "
            "and truncated=true for every valid positive requested range. The same absolute-path, "
            "parent-traversal, denied-path, unsafe-external-symlink, directory, binary, UTF-8, and "
            "configured file-size restrictions as read_file apply. It performs no external network "
            "access and requires no separate authentication. Prefer this tool when a symbol or "
            "search result already provides line numbers."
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
            "Read-only and side effect free. Returns FileInfo metadata for one known file or "
            "directory in an explicitly configured workspace. workspace is a configured name, not "
            "a filesystem path, and relative_path must remain relative to its repository root; "
            "absolute paths, parent traversal, denied paths, and unsafe external symlink targets "
            "are rejected. The result fields are workspace, relative_path, name, suffix, "
            "size_bytes, and is_directory. Missing paths raise the repository path-not-found "
            "error; unsupported filesystem entry types are rejected. The tool does not read "
            "complete file "
            "content and does not search for unknown paths. It performs no external network access "
            "and requires no separate authentication. Use find_files to locate a path and "
            "read_file or read_file_range for content."
        ),
        annotations=_read_only_annotations(),
    )
    def get_file_metadata(workspace: WorkspaceName, relative_path: RelativePath) -> FileInfo:
        return _call_safely(lambda: service.get_file_metadata(workspace, relative_path))
