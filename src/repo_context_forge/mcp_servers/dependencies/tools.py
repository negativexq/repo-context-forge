"""FastMCP adapters for deterministic dependency intelligence."""

from collections.abc import Callable

from mcp.server.fastmcp import FastMCP

from repo_context_forge.core.dependencies import DependencyAnalysisService
from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.models import (
    DependencyCycle,
    DependencyInventory,
    DependencyUsageResult,
    ExternalIntegration,
    InternalDependencyGraph,
    ModuleDependencyGraph,
)


def _safe[T](operation: Callable[[], T]) -> T:
    try:
        return operation()
    except RepositoryContextForgeError as exc:
        raise RuntimeError(str(exc)) from None


def register_dependency_tools(server: FastMCP, service: DependencyAnalysisService) -> None:
    @server.tool(
        name="get_external_dependencies",
        description=(
            "Parse supported dependency files and return directly declared packages with scopes, "
            "versions, and source locations. This does not resolve transitive dependencies."
        ),
    )
    def get_external_dependencies(
        workspace: str, include_development: bool = True, max_results: int = 1_000
    ) -> DependencyInventory:
        return _safe(
            lambda: service.get_external_dependencies(
                workspace, include_development=include_development, max_results=max_results
            )
        )

    @server.tool(
        name="get_internal_dependency_graph",
        description=(
            "Build a static Python import graph between repository modules without importing or "
            "executing repository code."
        ),
    )
    def get_internal_dependency_graph(
        workspace: str, max_edges: int = 5_000
    ) -> InternalDependencyGraph:
        return _safe(lambda: service.get_internal_dependency_graph(workspace, max_edges=max_edges))

    @server.tool(
        name="find_dependency_cycles",
        description=(
            "Find static cycles in the internal Python import graph. These syntax-level cycles "
            "are not proof of runtime failure."
        ),
    )
    def find_dependency_cycles(workspace: str, max_cycles: int = 100) -> list[DependencyCycle]:
        return _safe(lambda: service.find_dependency_cycles(workspace, max_cycles=max_cycles))

    @server.tool(
        name="find_external_integrations",
        description=(
            "Detect databases, brokers, frameworks, cloud services, and infrastructure from "
            "explicit dependency, import, and configuration evidence."
        ),
    )
    def find_external_integrations(
        workspace: str, max_results: int = 500
    ) -> list[ExternalIntegration]:
        return _safe(lambda: service.find_external_integrations(workspace, max_results=max_results))

    @server.tool(
        name="get_module_dependencies",
        description=(
            "Return static incoming and outgoing internal import relationships for one Python "
            "module or repository-relative file."
        ),
    )
    def get_module_dependencies(workspace: str, module_or_path: str) -> ModuleDependencyGraph:
        return _safe(lambda: service.get_module_dependencies(workspace, module_or_path))

    @server.tool(
        name="find_dependency_usage",
        description=(
            "Find source-grounded declarations and syntax-level usages of one dependency name. "
            "Aliases and dynamic loading may be missed."
        ),
    )
    def find_dependency_usage(
        workspace: str, dependency_name: str, max_results: int = 300
    ) -> DependencyUsageResult:
        return _safe(
            lambda: service.find_dependency_usage(
                workspace, dependency_name, max_results=max_results
            )
        )
