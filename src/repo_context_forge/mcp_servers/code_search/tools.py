"""FastMCP adapters for deterministic lexical repository search."""

from collections.abc import Callable

from mcp.server.fastmcp import FastMCP

from repo_context_forge.core.code_search import CodeSearchService
from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.models import EnvironmentVariableResult, FileInfo, SearchResult


def _safe[T](operation: Callable[[], T]) -> T:
    try:
        return operation()
    except RepositoryContextForgeError as exc:
        raise RuntimeError(str(exc)) from None


def register_code_search_tools(server: FastMCP, service: CodeSearchService) -> None:
    @server.tool(
        name="search_text",
        description=(
            "Search repository text files for an exact fragment. Use for known snippets, error "
            "messages, comments, configuration keys, or literal text."
        ),
    )
    def search_text(
        workspace: str,
        query: str,
        include_patterns: list[str] | None = None,
        exclude_patterns: list[str] | None = None,
        case_sensitive: bool = False,
        max_results: int = 100,
    ) -> SearchResult:
        return _safe(
            lambda: service.search_text(
                workspace,
                query,
                include_patterns=include_patterns,
                exclude_patterns=exclude_patterns,
                case_sensitive=case_sensitive,
                max_results=max_results,
            )
        )

    @server.tool(
        name="search_regex",
        description=(
            "Search safe repository text with a bounded Python regular expression. Use when the "
            "desired text has a known pattern."
        ),
    )
    def search_regex(
        workspace: str,
        pattern: str,
        include_patterns: list[str] | None = None,
        exclude_patterns: list[str] | None = None,
        case_sensitive: bool = True,
        max_results: int = 100,
    ) -> SearchResult:
        return _safe(
            lambda: service.search_regex(
                workspace,
                pattern,
                include_patterns=include_patterns,
                exclude_patterns=exclude_patterns,
                case_sensitive=case_sensitive,
                max_results=max_results,
            )
        )

    @server.tool(
        name="find_definitions",
        description=(
            "Lexically find likely class, function, type, or constant definitions. For exact "
            "Python definitions, prefer the Symbol MCP tools."
        ),
    )
    def find_definitions(workspace: str, name: str, max_results: int = 100) -> SearchResult:
        return _safe(lambda: service.find_definitions(workspace, name, max_results=max_results))

    @server.tool(
        name="find_references",
        description=(
            "Lexically find identifier-like mentions. Results may include comments and strings "
            "and do not resolve symbol identity."
        ),
    )
    def find_references(workspace: str, name: str, max_results: int = 200) -> SearchResult:
        return _safe(lambda: service.find_references(workspace, name, max_results=max_results))

    @server.tool(
        name="find_environment_variables",
        description=(
            "Find environment-variable names and source locations without reading denied .env "
            "files or returning secret values."
        ),
    )
    def find_environment_variables(
        workspace: str, max_results: int = 200
    ) -> EnvironmentVariableResult:
        return _safe(lambda: service.find_environment_variables(workspace, max_results=max_results))

    @server.tool(
        name="find_config_files",
        description=(
            "List likely configuration, build, and dependency files without reading their "
            "complete contents."
        ),
    )
    def find_config_files(workspace: str, limit: int = 200) -> list[FileInfo]:
        return _safe(lambda: service.find_config_files(workspace, limit=limit))
