"""FastMCP adapters for static Python AST intelligence."""

from collections.abc import Callable

from mcp.server.fastmcp import FastMCP

from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.core.symbols import PythonSymbolService
from repo_context_forge.models import (
    ModuleImport,
    PythonSymbol,
    SymbolKind,
    SymbolReferenceResult,
    SymbolSearchResult,
    SymbolSource,
)


def _safe[T](operation: Callable[[], T]) -> T:
    try:
        return operation()
    except RepositoryContextForgeError as exc:
        raise RuntimeError(str(exc)) from None


def register_symbol_tools(server: FastMCP, service: PythonSymbolService) -> None:
    @server.tool(
        name="list_symbols",
        description=(
            "List static Python classes, functions, methods, and selected module variables "
            "without sending complete files to the agent."
        ),
    )
    def list_symbols(
        workspace: str,
        relative_path: str | None = None,
        name_filter: str | None = None,
        kinds: list[SymbolKind] | None = None,
        max_results: int = 500,
    ) -> SymbolSearchResult:
        return _safe(
            lambda: service.list_symbols(
                workspace,
                relative_path=relative_path,
                name_filter=name_filter,
                kinds=kinds,
                max_results=max_results,
            )
        )

    @server.tool(
        name="get_symbol",
        description="Return static metadata for one Python symbol using its stable qualified name.",
    )
    def get_symbol(workspace: str, qualified_name: str) -> PythonSymbol:
        return _safe(lambda: service.get_symbol(workspace, qualified_name))

    @server.tool(
        name="find_symbol_definitions",
        description=(
            "Find exact Python AST definitions by name. Prefer this over lexical definition "
            "search for Python code."
        ),
    )
    def find_symbol_definitions(
        workspace: str, name: str, max_results: int = 100
    ) -> SymbolSearchResult:
        return _safe(
            lambda: service.find_symbol_definitions(workspace, name, max_results=max_results)
        )

    @server.tool(
        name="find_symbol_references",
        description=(
            "Find syntax-level Python references. Comments and strings are excluded, but results "
            "are not fully type-resolved."
        ),
    )
    def find_symbol_references(
        workspace: str,
        name: str,
        relative_path: str | None = None,
        max_results: int = 300,
    ) -> SymbolReferenceResult:
        return _safe(
            lambda: service.find_symbol_references(
                workspace,
                name,
                relative_path=relative_path,
                max_results=max_results,
            )
        )

    @server.tool(
        name="get_module_imports",
        description="Return static Python imports for one repository-relative module.",
    )
    def get_module_imports(workspace: str, relative_path: str) -> list[ModuleImport]:
        return _safe(lambda: service.get_module_imports(workspace, relative_path))

    @server.tool(
        name="get_symbol_source",
        description=(
            "Return only the source range belonging to one Python symbol, with repository-relative "
            "file and line references."
        ),
    )
    def get_symbol_source(
        workspace: str, qualified_name: str, max_chars: int = 30_000
    ) -> SymbolSource:
        return _safe(
            lambda: service.get_symbol_source(workspace, qualified_name, max_chars=max_chars)
        )

    @server.tool(
        name="get_callers",
        description="Find syntax-level Python call sites for a function or method name.",
    )
    def get_callers(
        workspace: str, function_name: str, max_results: int = 200
    ) -> SymbolReferenceResult:
        return _safe(lambda: service.get_callers(workspace, function_name, max_results=max_results))

    @server.tool(
        name="get_callees",
        description="List static calls inside one selected Python function or method body.",
    )
    def get_callees(
        workspace: str, qualified_name: str, max_results: int = 200
    ) -> SymbolReferenceResult:
        return _safe(
            lambda: service.get_callees(workspace, qualified_name, max_results=max_results)
        )
