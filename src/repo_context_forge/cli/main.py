"""Typer adapters for configuration and repository operations."""

import asyncio
import json
import platform
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import cast

import typer

from repo_context_forge.agent import AgentRuntime
from repo_context_forge.config import ConfigurationError, Settings, load_config
from repo_context_forge.context_engine import ContextPackGenerator
from repo_context_forge.core.code_search import CodeSearchService
from repo_context_forge.core.dependencies import DependencyAnalysisService
from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.core.factories import (
    create_agent_runtime,
    create_code_search_service,
    create_context_pack_generator,
    create_dependency_analysis_service,
    create_git_analysis_service,
    create_mcp_client_manager,
    create_model_client,
    create_model_registry,
    create_python_symbol_service,
    create_repository_service,
    create_tool_registry,
)
from repo_context_forge.core.git_analysis import GitAnalysisService
from repo_context_forge.core.model_registry import ModelRegistry
from repo_context_forge.core.repository import RepositoryService
from repo_context_forge.core.symbols import PythonSymbolService
from repo_context_forge.llm.client import ModelClient
from repo_context_forge.mcp_client.manager import MCPClientManager
from repo_context_forge.models import (
    AgentAnswer,
    AgentRunRequest,
    AgentRunTrace,
    ChatMessage,
    ChatRequest,
    ChatResponse,
    MCPServerHealth,
    MCPToolCallRequest,
    MCPToolDefinition,
    MCPToolResult,
    SearchResult,
    SymbolReferenceResult,
    SymbolSearchResult,
    TaskBundleRequest,
    ToolDefinition,
)

app = typer.Typer(help="Generate source-grounded repository context packs.")
workspace_app = typer.Typer(help="Inspect configured workspaces.")
repo_app = typer.Typer(help="Inspect repository files.")
search_app = typer.Typer(help="Run deterministic lexical repository searches.")
symbols_app = typer.Typer(help="Inspect Python symbols using static AST analysis.")
dependencies_app = typer.Typer(help="Inspect static dependency declarations and relationships.")
git_app = typer.Typer(help="Inspect local Git metadata through read-only operations.")
context_app = typer.Typer(help="Generate and inspect deterministic repository context packs.")
models_app = typer.Typer(help="Inspect and manually test configured local models.")
mcp_app = typer.Typer(help="Inspect and manually call configured local MCP servers.")
agent_app = typer.Typer(help="Ask source-grounded questions through the local read-only agent.")
app.add_typer(workspace_app, name="workspace")
app.add_typer(repo_app, name="repo")
app.add_typer(search_app, name="search")
app.add_typer(symbols_app, name="symbols")
app.add_typer(dependencies_app, name="dependencies")
app.add_typer(git_app, name="git")
app.add_typer(context_app, name="context")
app.add_typer(models_app, name="models")
app.add_typer(mcp_app, name="mcp")
app.add_typer(agent_app, name="agent")

_MAX_CLI_MESSAGE_CHARS = 10_000


def _package_version() -> str:
    try:
        return version("repo-context-forge")
    except PackageNotFoundError:
        from repo_context_forge import __version__

        return __version__


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    config_path: Path | None = typer.Option(
        None, "--config", help="Path to the YAML configuration file."
    ),
    version_flag: bool = typer.Option(
        False, "--version", help="Show the installed version and exit.", is_eager=True
    ),
) -> None:
    """Run repo-context-forge commands."""
    if version_flag:
        typer.echo(_package_version())
        raise typer.Exit()
    try:
        ctx.obj = load_config(config_path)
    except ConfigurationError as exc:
        typer.echo(f"Configuration error: {exc}", err=True)
        raise typer.Exit(code=1) from exc


def _settings(ctx: typer.Context) -> Settings:
    return cast(Settings, ctx.obj)


def _service(ctx: typer.Context) -> RepositoryService:
    return create_repository_service(_settings(ctx))


def _search_service(ctx: typer.Context) -> CodeSearchService:
    return create_code_search_service(_settings(ctx))


def _symbol_service(ctx: typer.Context) -> PythonSymbolService:
    return create_python_symbol_service(_settings(ctx))


def _dependency_service(ctx: typer.Context) -> DependencyAnalysisService:
    return create_dependency_analysis_service(_settings(ctx))


def _git_service(ctx: typer.Context) -> GitAnalysisService:
    return create_git_analysis_service(_settings(ctx))


def _context_service(ctx: typer.Context) -> ContextPackGenerator:
    return create_context_pack_generator(_settings(ctx))


def _model_registry(ctx: typer.Context) -> ModelRegistry:
    return create_model_registry(_settings(ctx))


def _model_client(ctx: typer.Context) -> ModelClient:
    return create_model_client(_settings(ctx))


def _mcp_manager(ctx: typer.Context) -> MCPClientManager:
    return create_mcp_client_manager(_settings(ctx))


def _agent_runtime(ctx: typer.Context) -> AgentRuntime:
    return create_agent_runtime(_settings(ctx))


def _print_agent_answer(answer: AgentAnswer) -> None:
    typer.echo(answer.answer)
    typer.echo(
        f"\nmodel={answer.model} iterations={answer.iterations} "
        f"tool_calls={len(answer.tool_calls)} duration_ms={answer.total_duration_ms}"
    )
    if answer.sources:
        typer.echo("Sources:")
        for source in answer.sources:
            location = source.relative_path
            if source.start_line is not None:
                location += f":{source.start_line}"
                if source.end_line is not None and source.end_line != source.start_line:
                    location += f"-{source.end_line}"
            typer.echo(f"- {location}")
    for warning in answer.warnings:
        typer.echo(f"Warning: {warning}")


def _print_chat_response(response: ChatResponse) -> None:
    if response.message.content:
        typer.echo(response.message.content)
    for call in response.message.tool_calls:
        typer.echo(f"Tool call: {call.name}")
        typer.echo(f"Arguments: {json.dumps(call.arguments, sort_keys=True)}")


def _print_mcp_result(result: MCPToolResult) -> None:
    for item in result.content:
        if item.text is not None:
            typer.echo(item.text)
        elif item.data is not None:
            typer.echo(json.dumps(item.data, ensure_ascii=False, sort_keys=True))
        else:
            typer.echo(f"[{item.type} content omitted]")
    if result.structured_content is not None:
        typer.echo(json.dumps(result.structured_content, ensure_ascii=False, sort_keys=True))
    if result.truncated:
        typer.echo("[MCP result truncated]")


def _print_search(result: SearchResult) -> None:
    for match in result.matches:
        column = match.column_start if match.column_start is not None else 0
        typer.echo(f"{match.relative_path}:{match.line_number}:{column}: {match.line_text}")
    if result.truncated:
        typer.echo("[results truncated]")


def _print_symbols(result: SymbolSearchResult) -> None:
    for symbol in result.symbols:
        location = symbol.location
        typer.echo(
            f"{symbol.qualified_name} [{symbol.kind}] "
            f"Source: {location.relative_path}:{location.start_line}-{location.end_line}"
        )
    for failure in result.parse_failures:
        typer.echo(f"Parse failure: {failure.relative_path}: {failure.message}", err=True)
    if result.truncated:
        typer.echo("[results truncated]")


def _print_references(result: SymbolReferenceResult) -> None:
    for reference in result.references:
        column = reference.column_start if reference.column_start is not None else 0
        typer.echo(
            f"{reference.relative_path}:{reference.line_number}:{column} "
            f"[{reference.reference_kind}] {reference.symbol_name}: {reference.line_text}"
        )
    if result.truncated:
        typer.echo("[results truncated]")


@app.command()
def doctor() -> None:
    """Run lightweight local installation checks."""
    typer.echo(f"Python: {platform.python_version()}")
    typer.echo(f"Package import: {_package_version()}")
    typer.echo("Configuration import: ok")


@workspace_app.command("list")
def list_workspaces(ctx: typer.Context) -> None:
    """List configured workspaces in deterministic order."""
    try:
        workspaces = _service(ctx).list_workspaces()
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for workspace in workspaces:
        typer.echo(workspace.name)


@repo_app.command("tree")
def repository_tree(
    ctx: typer.Context,
    workspace: str,
    max_depth: int | None = typer.Option(None, "--max-depth"),
    max_entries: int | None = typer.Option(None, "--max-entries"),
) -> None:
    """Print a bounded repository tree."""
    try:
        tree = _service(ctx).get_repository_tree(workspace, max_depth, max_entries)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for entry in tree.entries:
        suffix = "/" if entry.kind == "directory" else ""
        typer.echo(f"{entry.path}{suffix}")
    if tree.truncated:
        typer.echo("[tree truncated]")


@repo_app.command("find")
def find_files(ctx: typer.Context, workspace: str, pattern: str, limit: int = 200) -> None:
    """Print files matching a repository-relative glob pattern."""
    try:
        files = _service(ctx).find_files(workspace, pattern, limit)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for file_info in files:
        typer.echo(file_info.relative_path)


@repo_app.command("read")
def read_file(
    ctx: typer.Context,
    workspace: str,
    relative_path: str,
    max_chars: int = 30_000,
) -> None:
    """Print bounded UTF-8 text from one repository file."""
    try:
        content = _service(ctx).read_file(workspace, relative_path, max_chars)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(content.content, nl=False)


@repo_app.command("read-range")
def read_range(
    ctx: typer.Context,
    workspace: str,
    relative_path: str,
    start_line: int,
    end_line: int,
) -> None:
    """Print a one-indexed line range from one repository file."""
    try:
        content = _service(ctx).read_file_range(workspace, relative_path, start_line, end_line)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(content.content, nl=False)


@repo_app.command("metadata")
def metadata(ctx: typer.Context, workspace: str, relative_path: str) -> None:
    """Print metadata for one repository path."""
    try:
        info = _service(ctx).get_file_metadata(workspace, relative_path)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"path: {info.relative_path}")
    typer.echo(f"name: {info.name}")
    typer.echo(f"suffix: {info.suffix}")
    typer.echo(f"size_bytes: {info.size_bytes}")
    typer.echo(f"is_directory: {info.is_directory}")


@search_app.command("text")
def search_text(ctx: typer.Context, workspace: str, query: str, max_results: int = 100) -> None:
    """Search safe repository text for an exact fragment."""
    try:
        result = _search_service(ctx).search_text(workspace, query, max_results=max_results)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_search(result)


@search_app.command("regex")
def search_regex(ctx: typer.Context, workspace: str, pattern: str, max_results: int = 100) -> None:
    """Search safe repository text with a bounded Python regex."""
    try:
        result = _search_service(ctx).search_regex(workspace, pattern, max_results=max_results)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_search(result)


@search_app.command("definitions")
def lexical_definitions(
    ctx: typer.Context, workspace: str, name: str, max_results: int = 100
) -> None:
    """Find likely definitions lexically across safe text files."""
    try:
        result = _search_service(ctx).find_definitions(workspace, name, max_results=max_results)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_search(result)


@search_app.command("references")
def lexical_references(
    ctx: typer.Context, workspace: str, name: str, max_results: int = 200
) -> None:
    """Find identifier-like references lexically, including comments and strings."""
    try:
        result = _search_service(ctx).find_references(workspace, name, max_results=max_results)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_search(result)


@search_app.command("env")
def environment_variables(ctx: typer.Context, workspace: str, max_results: int = 200) -> None:
    """List referenced environment-variable names without values."""
    try:
        result = _search_service(ctx).find_environment_variables(workspace, max_results=max_results)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for reference in result.references:
        typer.echo(
            f"{reference.relative_path}:{reference.line_number} "
            f"[{reference.reference_style}] {reference.variable_name}"
        )


@search_app.command("config-files")
def config_files(ctx: typer.Context, workspace: str, limit: int = 200) -> None:
    """List likely configuration, build, and dependency files."""
    try:
        files = _search_service(ctx).find_config_files(workspace, limit=limit)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for file_info in files:
        typer.echo(file_info.relative_path)


@symbols_app.command("list")
def list_symbols(
    ctx: typer.Context,
    workspace: str,
    relative_path: str | None = typer.Option(None, "--file"),
    max_results: int = 500,
) -> None:
    """List Python AST symbols in one file or a workspace."""
    try:
        result = _symbol_service(ctx).list_symbols(
            workspace, relative_path=relative_path, max_results=max_results
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_symbols(result)


@symbols_app.command("find")
def find_symbols(ctx: typer.Context, workspace: str, name: str, max_results: int = 100) -> None:
    """Find exact Python AST definitions by name."""
    try:
        result = _symbol_service(ctx).find_symbol_definitions(
            workspace, name, max_results=max_results
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_symbols(result)


@symbols_app.command("get")
def get_symbol(ctx: typer.Context, workspace: str, qualified_name: str) -> None:
    """Return metadata for one qualified Python symbol."""
    try:
        symbol = _symbol_service(ctx).get_symbol(workspace, qualified_name)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    location = symbol.location
    typer.echo(f"{symbol.qualified_name} [{symbol.kind}]")
    typer.echo(f"Source: {location.relative_path}:{location.start_line}-{location.end_line}")
    if symbol.signature:
        typer.echo(f"Signature: {symbol.signature}")


@symbols_app.command("references")
def symbol_references(
    ctx: typer.Context, workspace: str, name: str, max_results: int = 300
) -> None:
    """Find syntax-level Python references by name."""
    try:
        result = _symbol_service(ctx).find_symbol_references(
            workspace, name, max_results=max_results
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_references(result)


@symbols_app.command("imports")
def module_imports(ctx: typer.Context, workspace: str, relative_path: str) -> None:
    """List static imports in one Python module."""
    try:
        imports = _symbol_service(ctx).get_module_imports(workspace, relative_path)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for item in imports:
        names = ",".join(item.imported_names)
        typer.echo(
            f"{item.relative_path}:{item.line_number} {'.' * item.level}{item.module} {names}"
        )


@symbols_app.command("source")
def symbol_source(
    ctx: typer.Context, workspace: str, qualified_name: str, max_chars: int = 30_000
) -> None:
    """Print only the secured source range for one Python symbol."""
    try:
        source = _symbol_service(ctx).get_symbol_source(
            workspace, qualified_name, max_chars=max_chars
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(
        f"Source: {source.symbol.location.relative_path}:{source.start_line}-{source.end_line}"
    )
    typer.echo(source.content, nl=False)


@symbols_app.command("callers")
def callers(ctx: typer.Context, workspace: str, name: str, max_results: int = 200) -> None:
    """Find syntax-level callers by final function name."""
    try:
        result = _symbol_service(ctx).get_callers(workspace, name, max_results=max_results)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_references(result)


@symbols_app.command("callees")
def callees(
    ctx: typer.Context, workspace: str, qualified_name: str, max_results: int = 200
) -> None:
    """List syntax-level calls inside one selected function body."""
    try:
        result = _symbol_service(ctx).get_callees(
            workspace, qualified_name, max_results=max_results
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_references(result)


@dependencies_app.command("list")
def dependency_list(
    ctx: typer.Context,
    workspace: str,
    include_development: bool = typer.Option(True, "--include-development/--runtime-only"),
    max_results: int = 1_000,
) -> None:
    """List directly declared dependencies and their source locations."""
    try:
        result = _dependency_service(ctx).get_external_dependencies(
            workspace,
            include_development=include_development,
            max_results=max_results,
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for item in result.dependencies:
        line = f":{item.line_number}" if item.line_number is not None else ""
        version = item.version_specifier or ""
        typer.echo(f"{item.name}{version} [{item.scope}] Source: {item.relative_path}{line}")
    for failure in result.parse_failures:
        typer.echo(f"Parse failure: {failure.relative_path}: {failure.message}", err=True)


@dependencies_app.command("graph")
def dependency_graph(ctx: typer.Context, workspace: str, max_edges: int = 5_000) -> None:
    """Print static internal Python import edges."""
    try:
        graph = _dependency_service(ctx).get_internal_dependency_graph(
            workspace, max_edges=max_edges
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for edge in graph.edges:
        typer.echo(
            f"{edge.source_module} -> {edge.target_module} "
            f"Source: {edge.source_path}:{edge.line_number}"
        )


@dependencies_app.command("cycles")
def dependency_cycles(ctx: typer.Context, workspace: str, max_cycles: int = 100) -> None:
    """Print canonical static Python import cycles."""
    try:
        cycles = _dependency_service(ctx).find_dependency_cycles(workspace, max_cycles=max_cycles)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for cycle in cycles:
        typer.echo(" -> ".join(cycle.modules))


@dependencies_app.command("integrations")
def dependency_integrations(ctx: typer.Context, workspace: str, max_results: int = 500) -> None:
    """Print rule-based external integration evidence."""
    try:
        integrations = _dependency_service(ctx).find_external_integrations(
            workspace, max_results=max_results
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for item in integrations:
        line = f":{item.line_number}" if item.line_number is not None else ""
        typer.echo(
            f"{item.name} [{item.category}/{item.confidence}] "
            f"Source: {item.relative_path}{line} ({item.evidence})"
        )


@dependencies_app.command("module")
def module_dependencies(ctx: typer.Context, workspace: str, module_or_path: str) -> None:
    """Print incoming and outgoing imports for one internal Python module."""
    try:
        graph = _dependency_service(ctx).get_module_dependencies(workspace, module_or_path)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for edge in graph.incoming:
        typer.echo(f"incoming: {edge.source_module} -> {edge.target_module}")
    for edge in graph.outgoing:
        typer.echo(f"outgoing: {edge.source_module} -> {edge.target_module}")


@dependencies_app.command("usage")
def dependency_usage(
    ctx: typer.Context, workspace: str, dependency_name: str, max_results: int = 300
) -> None:
    """Print declarations and lexical references for one dependency."""
    try:
        result = _dependency_service(ctx).find_dependency_usage(
            workspace, dependency_name, max_results=max_results
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for item in result.declarations:
        typer.echo(f"declaration: {item.relative_path}: {item.name}")
    _print_search(result.usages)


@git_app.command("state")
def git_state(ctx: typer.Context, workspace: str) -> None:
    """Print read-only Git repository state."""
    try:
        state = _git_service(ctx).get_repository_state(workspace)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"is_git_repository: {state.is_git_repository}")
    typer.echo(f"branch: {state.branch or '(detached or unavailable)'}")
    typer.echo(f"head_commit: {state.head_commit or '(unavailable)'}")
    typer.echo(f"is_dirty: {state.is_dirty}")


@git_app.command("status")
def git_status(
    ctx: typer.Context,
    workspace: str,
    include_untracked: bool = typer.Option(True, "--include-untracked/--no-untracked"),
) -> None:
    """Print staged, unstaged, and optional untracked changes."""
    try:
        result = _git_service(ctx).get_status(workspace, include_untracked=include_untracked)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for item in result.files:
        stage = "staged" if item.staged else "unstaged"
        typer.echo(f"{stage} {item.status}: {item.relative_path}")


@git_app.command("log")
def git_log(ctx: typer.Context, workspace: str, limit: int = 20) -> None:
    """Print bounded recent commit metadata."""
    try:
        result = _git_service(ctx).get_recent_commits(workspace, limit=limit)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for commit in result.commits:
        typer.echo(f"{commit.short_hash} {commit.authored_at.isoformat()} {commit.subject}")


@git_app.command("changed-files")
def git_changed_files(
    ctx: typer.Context,
    workspace: str,
    revision: str = typer.Option("HEAD", "--revision"),
    parent: int = typer.Option(1, "--parent"),
    max_results: int = 500,
) -> None:
    """Print files changed by one commit relative to a parent."""
    try:
        files = _git_service(ctx).get_changed_files(
            workspace, revision=revision, parent=parent, max_results=max_results
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for item in files:
        typer.echo(f"{item.change_type}: {item.relative_path}")


@git_app.command("compare")
def git_compare(
    ctx: typer.Context,
    workspace: str,
    base_revision: str,
    target_revision: str,
    max_results: int = 1_000,
) -> None:
    """Print changed files between two validated revisions."""
    try:
        result = _git_service(ctx).compare_revisions(
            workspace, base_revision, target_revision, max_results=max_results
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for item in result.files:
        typer.echo(f"{item.change_type}: {item.relative_path}")


@git_app.command("file-history")
def git_file_history(
    ctx: typer.Context,
    workspace: str,
    relative_path: str,
    limit: int = 20,
    follow_renames: bool = typer.Option(True, "--follow-renames/--no-follow-renames"),
) -> None:
    """Print bounded history for one secured repository file."""
    try:
        history = _git_service(ctx).get_file_history(
            workspace, relative_path, limit=limit, follow_renames=follow_renames
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for entry in history:
        typer.echo(f"{entry.commit.short_hash} {entry.relative_path} {entry.commit.subject}")


@git_app.command("changed-symbols")
def git_changed_symbols(
    ctx: typer.Context,
    workspace: str,
    base_revision: str = typer.Option("HEAD~1", "--base"),
    target_revision: str = typer.Option("HEAD", "--target"),
    max_results: int = 300,
) -> None:
    """Print Python symbols overlapping changed target lines."""
    try:
        symbols = _git_service(ctx).get_recently_changed_symbols(
            workspace,
            base_revision=base_revision,
            target_revision=target_revision,
            max_results=max_results,
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for symbol in symbols:
        location = symbol.location
        typer.echo(
            f"{symbol.qualified_name} [{symbol.kind}] "
            f"Source: {location.relative_path}:{location.start_line}-{location.end_line}"
        )


@context_app.command("generate")
def context_generate(
    ctx: typer.Context,
    workspace: str,
    force: bool = typer.Option(False, "--force"),
) -> None:
    """Generate a deterministic context pack outside the analyzed repository."""
    try:
        result = _context_service(ctx).generate(workspace, force=force)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Output: {result.output_directory}")
    for artifact in result.manifest.artifacts:
        typer.echo(artifact.relative_output_path)


@context_app.command("validate")
def context_validate(ctx: typer.Context, workspace: str) -> None:
    """Validate context artifact presence, schema, boundaries, and hashes."""
    try:
        result = _context_service(ctx).validate(workspace)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"valid: {result.valid}")
    for error in result.errors:
        typer.echo(f"Error: {error}", err=True)
    if not result.valid:
        raise typer.Exit(code=1)


@context_app.command("freshness")
def context_freshness(ctx: typer.Context, workspace: str) -> None:
    """Compare context metadata with current deterministic state."""
    try:
        result = _context_service(ctx).get_freshness(workspace)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"status: {result.status}")
    for reason in result.reasons:
        typer.echo(f"reason: {reason}")


@context_app.command("manifest")
def context_manifest(ctx: typer.Context, workspace: str) -> None:
    """Print bounded manifest metadata without artifact bodies."""
    try:
        manifest = _context_service(ctx).inspect_manifest(workspace)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"workspace: {manifest.workspace}")
    typer.echo(f"schema_version: {manifest.schema_version}")
    typer.echo(f"generator_version: {manifest.generator_version}")
    typer.echo(f"repository_head: {manifest.repository_head or '(unavailable)'}")
    typer.echo(f"artifacts: {len(manifest.artifacts)}")


@context_app.command("list")
def context_list(ctx: typer.Context, workspace: str) -> None:
    """List generated artifacts and hashes."""
    try:
        artifacts = _context_service(ctx).list_artifacts(workspace)
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for artifact in artifacts:
        typer.echo(f"{artifact.relative_output_path} {artifact.content_hash}")


@context_app.command("read")
def context_read(
    ctx: typer.Context,
    workspace: str,
    artifact_name: str,
    max_chars: int = typer.Option(100_000, "--max-chars"),
) -> None:
    """Read one bounded allowlisted context artifact."""
    try:
        artifact = _context_service(ctx).read_artifact(
            workspace, artifact_name, max_chars=max_chars
        )
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(artifact.content, nl=False)
    if artifact.truncated:
        typer.echo("\n[artifact read truncated]")


@context_app.command("bundle")
def context_bundle(
    ctx: typer.Context,
    workspace: str,
    bundle_name: str,
    objective: str = typer.Option(..., "--objective"),
    terms: list[str] | None = typer.Option(None, "--term"),
    files: list[str] | None = typer.Option(None, "--file"),
    max_files: int = typer.Option(20, "--max-files"),
    max_symbols: int = typer.Option(50, "--max-symbols"),
) -> None:
    """Create a bounded deterministic task-specific context bundle."""
    try:
        result = _context_service(ctx).create_task_bundle(
            workspace,
            TaskBundleRequest(
                name=bundle_name,
                objective=objective,
                seed_terms=terms or [],
                seed_files=files or [],
                max_files=max_files,
                max_symbols=max_symbols,
            ),
        )
    except (RepositoryContextForgeError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(result.relative_output_path)


@models_app.command("list")
def models_list(ctx: typer.Context) -> None:
    """List configured local models without contacting providers."""
    models = _model_registry(ctx).list_models()
    if not models:
        typer.echo("No models configured.")
        return
    for model in models:
        typer.echo(
            f"{model.name} provider={model.provider} model={model.model} "
            f"enabled={str(model.enabled).lower()} "
            f"tool_calling={str(model.tool_calling).lower()} base_url={model.base_url}"
        )


@models_app.command("health")
def models_health(
    ctx: typer.Context,
    model_name: str | None = typer.Argument(None),
) -> None:
    """Contact one provider and report model reachability and availability."""
    try:
        health = asyncio.run(_model_client(ctx).health_check(model_name))
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"configured_name: {health.configured_name}")
    typer.echo(f"provider: {health.provider}")
    typer.echo(f"model: {health.model}")
    typer.echo(f"reachable: {str(health.reachable).lower()}")
    typer.echo(f"model_available: {str(health.model_available).lower()}")
    if health.latency_ms is not None:
        typer.echo(f"latency_ms: {health.latency_ms}")
    if health.error:
        typer.echo(f"error: {health.error}", err=True)
    if not health.reachable or not health.model_available:
        raise typer.Exit(code=1)


@models_app.command("chat")
def models_chat(
    ctx: typer.Context,
    model_or_message: str,
    message: str | None = typer.Argument(None),
) -> None:
    """Send one bounded user message without role injection or tool execution."""
    try:
        registry = _model_registry(ctx)
        selected = model_or_message if message is not None else registry.get_default_model_name()
        user_message = message if message is not None else model_or_message
        if len(user_message) > _MAX_CLI_MESSAGE_CHARS:
            raise ValueError("message exceeds the CLI character limit")
        response = asyncio.run(
            _model_client(ctx).chat(
                ChatRequest(
                    model=selected,
                    messages=[
                        ChatMessage(role="system", content="You are a concise assistant."),
                        ChatMessage(role="user", content=user_message),
                    ],
                )
            )
        )
    except (RepositoryContextForgeError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_chat_response(response)


@models_app.command("tool-test")
def models_tool_test(
    ctx: typer.Context,
    model_name: str | None = typer.Argument(None),
) -> None:
    """Request and validate one synthetic tool call without executing it."""
    tool = ToolDefinition(
        name="find_symbol_definitions",
        description="Find exact Python symbol definitions.",
        input_schema={
            "type": "object",
            "properties": {
                "workspace": {"type": "string"},
                "name": {"type": "string"},
            },
            "required": ["workspace", "name"],
            "additionalProperties": False,
        },
    )
    try:
        registry = _model_registry(ctx)
        selected = model_name or registry.get_default_model_name()
        response = asyncio.run(
            _model_client(ctx).chat(
                ChatRequest(
                    model=selected,
                    messages=[
                        ChatMessage(
                            role="user",
                            content=("Find where RepositoryService is defined in workspace demo."),
                        )
                    ],
                    tools=[tool],
                    temperature=0,
                )
            )
        )
        if not response.message.tool_calls:
            raise ValueError("model did not return a tool call")
        call = response.message.tool_calls[0]
        if call.name != tool.name:
            raise ValueError("model returned the wrong tool name")
        if call.arguments.get("workspace") != "demo":
            raise ValueError("tool call workspace argument is invalid")
        if call.arguments.get("name") != "RepositoryService":
            raise ValueError("tool call name argument is invalid")
    except (RepositoryContextForgeError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_chat_response(response)


@mcp_app.command("servers")
def mcp_servers(ctx: typer.Context) -> None:
    """List configured servers without starting child processes."""
    summaries = asyncio.run(_mcp_manager(ctx).list_servers())
    if not summaries:
        typer.echo("No MCP servers configured.")
        return
    for server in summaries:
        typer.echo(
            f"{server.name} namespace={server.namespace} transport={server.transport} "
            f"enabled={str(server.enabled).lower()} status={server.status}"
        )


@mcp_app.command("health")
def mcp_health(ctx: typer.Context, server_name: str | None = typer.Argument(None)) -> None:
    """Initialize configured servers and report bounded health metadata."""

    async def operation() -> list[MCPServerHealth]:
        async with _mcp_manager(ctx) as manager:
            return await manager.health_check(server_name)

    try:
        health = asyncio.run(operation())
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    failed = False
    for item in health:
        reachable = item.reachable
        initialized = item.initialized
        failed = failed or not reachable or not initialized
        typer.echo(
            f"{item.name} reachable={str(reachable).lower()} "
            f"initialized={str(initialized).lower()} tools={item.tool_count} "
            f"latency_ms={item.latency_ms}"
        )
        error = item.error
        if error:
            typer.echo(f"error: {error}", err=True)
    if failed:
        raise typer.Exit(code=1)


@mcp_app.command("tools")
def mcp_tools(ctx: typer.Context) -> None:
    """Discover namespaced tools without printing complete schemas."""

    async def operation() -> list[MCPToolDefinition]:
        async with _mcp_manager(ctx) as manager:
            return await manager.discover_tools()

    try:
        tools = asyncio.run(operation())
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for tool in tools:
        description = tool.description[:200]
        typer.echo(
            f"{tool.qualified_name} server={tool.server_name} "
            f"original={tool.original_name} - {description}"
        )


@mcp_app.command("tool")
def mcp_tool(ctx: typer.Context, qualified_name: str) -> None:
    """Inspect one discovered tool and its input schema."""

    async def operation() -> MCPToolDefinition:
        async with _mcp_manager(ctx) as manager:
            return await manager.get_tool(qualified_name)

    try:
        tool = asyncio.run(operation())
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"qualified_name: {tool.qualified_name}")
    typer.echo(f"description: {tool.description}")
    typer.echo(json.dumps(tool.input_schema, ensure_ascii=False, sort_keys=True, indent=2))


@mcp_app.command("call")
def mcp_call(
    ctx: typer.Context,
    qualified_name: str,
    arguments_json: str = typer.Option(..., "--arguments"),
) -> None:
    """Manually execute exactly one configured, discovered, schema-validated tool."""
    try:
        parsed = json.loads(arguments_json)
        if not isinstance(parsed, dict):
            raise ValueError("MCP tool arguments must be a JSON object")

        async def operation() -> MCPToolResult:
            async with _mcp_manager(ctx) as manager:
                return await manager.call_tool(
                    MCPToolCallRequest(qualified_name=qualified_name, arguments=parsed)
                )

        result = asyncio.run(operation())
    except (json.JSONDecodeError, RepositoryContextForgeError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_mcp_result(result)
    if result.is_error:
        raise typer.Exit(code=1)


@mcp_app.command("llm-tools")
def mcp_llm_tools(ctx: typer.Context) -> None:
    """Print provider-safe tool definitions without contacting a model."""

    async def operation() -> list[ToolDefinition]:
        async with _mcp_manager(ctx) as manager:
            registry = create_tool_registry(_settings(ctx), await manager.discover_tools())
            return list(registry.to_llm_tool_definitions())

    try:
        tools = asyncio.run(operation())
    except RepositoryContextForgeError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for tool in tools:
        typer.echo(
            json.dumps(
                {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.input_schema,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )


def _agent_request(
    workspace: str,
    question: str,
    model: str | None,
    servers: list[str] | None,
    tools: list[str] | None,
) -> AgentRunRequest:
    return AgentRunRequest(
        workspace=workspace,
        question=question,
        model_name=model,
        allowed_servers=servers,
        allowed_tools=tools,
    )


@agent_app.command("ask")
def agent_ask(
    ctx: typer.Context,
    workspace: str,
    question: str,
    model: str | None = typer.Option(None, "--model"),
    servers: list[str] | None = typer.Option(None, "--server"),
    tools: list[str] | None = typer.Option(None, "--tool"),
) -> None:
    """Run one stateless, bounded, read-only repository question."""
    try:
        answer = asyncio.run(
            _agent_runtime(ctx).run(_agent_request(workspace, question, model, servers, tools))
        )
    except (RepositoryContextForgeError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_agent_answer(answer)


@agent_app.command("trace")
def agent_trace(
    ctx: typer.Context,
    workspace: str,
    question: str,
    model: str | None = typer.Option(None, "--model"),
    servers: list[str] | None = typer.Option(None, "--server"),
    tools: list[str] | None = typer.Option(None, "--tool"),
) -> None:
    """Run the agent and print a bounded diagnostic trace without raw payloads."""
    try:
        trace = asyncio.run(
            _agent_runtime(ctx).run_with_trace(
                _agent_request(workspace, question, model, servers, tools)
            )
        )
    except (RepositoryContextForgeError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    _print_agent_trace(trace)
    if trace.failure is not None:
        raise typer.Exit(code=1)


def _print_agent_trace(trace: AgentRunTrace) -> None:
    for iteration in trace.iterations:
        typer.echo(
            f"iteration={iteration.index} finish_reason={iteration.model_response.finish_reason} "
            f"duration_ms={iteration.duration_ms}"
        )
        for call in iteration.tool_calls:
            typer.echo(
                f"tool={call.qualified_tool_name} status={call.status} "
                f"duration_ms={call.duration_ms} result_chars={call.result_chars}"
            )
    if trace.final_answer is not None:
        _print_agent_answer(trace.final_answer)
    if trace.failure is not None:
        typer.echo(f"Error: {trace.failure}", err=True)


@agent_app.command("tools")
def agent_tools(
    ctx: typer.Context,
    workspace: str,
    servers: list[str] | None = typer.Option(None, "--server"),
    tools: list[str] | None = typer.Option(None, "--tool"),
) -> None:
    """List the policy-filtered LLM tools without calling a model."""
    request = _agent_request(workspace, "List available tools.", None, servers, tools)
    try:
        definitions = asyncio.run(_agent_runtime(ctx).available_tools(request))
        registry = create_tool_registry(_settings(ctx), definitions)
    except (RepositoryContextForgeError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for tool in registry.to_llm_tool_definitions():
        typer.echo(f"{tool.name} - {tool.description[:200]}")


if __name__ == "__main__":
    app()
