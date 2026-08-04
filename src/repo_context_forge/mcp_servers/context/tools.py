"""FastMCP adapters for deterministic context-pack operations."""

from collections.abc import Callable

from mcp.server.fastmcp import FastMCP

from repo_context_forge.context_engine import ContextPackGenerator
from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.models import (
    ContextArtifact,
    ContextArtifactContent,
    ContextPackFreshness,
    ContextPackManifest,
    ContextPackResult,
    ContextPackValidationResult,
    TaskBundleRequest,
    TaskBundleResult,
)


def _safe[T](operation: Callable[[], T]) -> T:
    try:
        return operation()
    except RepositoryContextForgeError as exc:
        raise RuntimeError(str(exc)) from None


def register_context_tools(server: FastMCP, service: ContextPackGenerator) -> None:
    @server.tool(
        name="generate_context_pack",
        description=(
            "Generate a deterministic, source-grounded repository context pack in the configured "
            "writable output directory. This does not modify the analyzed repository."
        ),
    )
    def generate_context_pack(
        workspace: str, force: bool = False, include_git_history: bool | None = None
    ) -> ContextPackResult:
        return _safe(
            lambda: service.generate(
                workspace, force=force, include_git_history=include_git_history
            )
        )

    @server.tool(
        name="validate_context_pack",
        description=(
            "Validate required artifacts, manifest integrity, output boundaries, and content "
            "hashes for an existing context pack."
        ),
    )
    def validate_context_pack(workspace: str) -> ContextPackValidationResult:
        return _safe(lambda: service.validate(workspace))

    @server.tool(
        name="get_context_pack_freshness",
        description=(
            "Compare an existing context pack with current Git state, configuration, and "
            "generator version without regenerating it."
        ),
    )
    def get_context_pack_freshness(workspace: str) -> ContextPackFreshness:
        return _safe(lambda: service.get_freshness(workspace))

    @server.tool(
        name="inspect_context_manifest",
        description="Return manifest metadata without reading every generated context artifact.",
    )
    def inspect_context_manifest(workspace: str) -> ContextPackManifest:
        return _safe(lambda: service.inspect_manifest(workspace))

    @server.tool(
        name="create_task_bundle",
        description=(
            "Create a bounded task-specific context bundle using lexical search, static symbols, "
            "dependencies, and read-only Git evidence."
        ),
    )
    def create_task_bundle(
        workspace: str,
        name: str,
        objective: str,
        seed_terms: list[str] | None = None,
        seed_files: list[str] | None = None,
        max_files: int = 20,
        max_symbols: int = 50,
    ) -> TaskBundleResult:
        request = TaskBundleRequest(
            name=name,
            objective=objective,
            seed_terms=seed_terms or [],
            seed_files=seed_files or [],
            max_files=max_files,
            max_symbols=max_symbols,
        )
        return _safe(lambda: service.create_task_bundle(workspace, request))

    @server.tool(
        name="list_context_artifacts",
        description="List generated context artifacts and integrity metadata for one workspace.",
    )
    def list_context_artifacts(workspace: str) -> list[ContextArtifact]:
        return _safe(lambda: service.list_artifacts(workspace))

    @server.tool(
        name="read_context_artifact",
        description=(
            "Read one bounded allowlisted generated context artifact. This cannot read arbitrary "
            "filesystem paths or analyzed repository files."
        ),
    )
    def read_context_artifact(
        workspace: str, artifact_name: str, max_chars: int = 100_000
    ) -> ContextArtifactContent:
        return _safe(lambda: service.read_artifact(workspace, artifact_name, max_chars=max_chars))
