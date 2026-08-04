from collections.abc import Callable
from typing import Any

import pytest

from repo_context_forge.core.exceptions import InvalidSearchQuery, PythonSymbolNotFound
from repo_context_forge.mcp_servers.code_search.tools import register_code_search_tools
from repo_context_forge.mcp_servers.symbols.tools import register_symbol_tools
from repo_context_forge.models import SearchResult, SymbolSearchResult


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


class FakeSearchService:
    def search_text(self, workspace: str, query: str, **kwargs: object) -> SearchResult:
        if not query:
            raise InvalidSearchQuery("search query must not be empty")
        return SearchResult(
            query=query, matches=[], truncated=False, files_scanned=1, files_matched=0
        )

    search_regex = search_text
    find_definitions = search_text
    find_references = search_text

    def find_environment_variables(self, workspace: str, **kwargs: object) -> object:
        return {"references": [], "truncated": False, "files_scanned": 1}

    def find_config_files(self, workspace: str, **kwargs: object) -> list[object]:
        return []


class FakeSymbolService:
    def list_symbols(self, workspace: str, **kwargs: object) -> SymbolSearchResult:
        return SymbolSearchResult(symbols=[], truncated=False, files_scanned=1)

    find_symbol_definitions = list_symbols

    def get_symbol(self, workspace: str, qualified_name: str) -> object:
        raise PythonSymbolNotFound("Python symbol was not found")

    def find_symbol_references(self, workspace: str, name: str, **kwargs: object) -> object:
        return {"references": [], "truncated": False, "files_scanned": 1}

    get_callers = find_symbol_references
    get_callees = find_symbol_references

    def get_module_imports(self, workspace: str, relative_path: str) -> list[object]:
        return []

    def get_symbol_source(self, workspace: str, qualified_name: str, **kwargs: object) -> object:
        return {}


def test_code_search_tools_registered_delegate_and_translate() -> None:
    server = FakeServer()
    register_code_search_tools(server, FakeSearchService())  # type: ignore[arg-type]
    assert set(server.tools) == {
        "search_text",
        "search_regex",
        "find_definitions",
        "find_references",
        "find_environment_variables",
        "find_config_files",
    }
    assert all(description for _, description in server.tools.values())
    result = server.tools["search_text"][0]("repo", "needle")
    assert result.model_dump(mode="json")["query"] == "needle"
    with pytest.raises(RuntimeError, match="must not be empty"):
        server.tools["search_text"][0]("repo", "")


def test_symbol_tools_registered_and_translate() -> None:
    server = FakeServer()
    register_symbol_tools(server, FakeSymbolService())  # type: ignore[arg-type]
    assert set(server.tools) == {
        "list_symbols",
        "get_symbol",
        "find_symbol_definitions",
        "find_symbol_references",
        "get_module_imports",
        "get_symbol_source",
        "get_callers",
        "get_callees",
    }
    assert all(description for _, description in server.tools.values())
    assert server.tools["list_symbols"][0]("repo").model_dump(mode="json")["files_scanned"] == 1
    with pytest.raises(RuntimeError, match="not found"):
        server.tools["get_symbol"][0]("repo", "missing")
