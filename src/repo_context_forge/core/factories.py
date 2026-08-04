"""Explicit application construction factories."""

from repo_context_forge.agent import AgentPromptBuilder, AgentRuntime, SourceExtractor
from repo_context_forge.config import Settings
from repo_context_forge.context_engine import (
    ContextPackGenerator,
    ContextPackWriter,
    RepositoryContextCollector,
)
from repo_context_forge.context_engine.generator import configuration_hash
from repo_context_forge.core.exceptions import ContextOutputError
from repo_context_forge.infrastructure import GitCommandRunner
from repo_context_forge.llm.base import LLMProvider
from repo_context_forge.llm.client import ModelClient
from repo_context_forge.mcp_client.connection import MCPServerConnection
from repo_context_forge.mcp_client.manager import MCPClientManager
from repo_context_forge.models.mcp import MCPToolDefinition
from repo_context_forge.parsing import PythonAstParser
from repo_context_forge.security.path_policy import RepositoryPathPolicy

from .code_search import CodeSearchService
from .dependencies import DependencyAnalysisService
from .git_analysis import GitAnalysisService
from .model_registry import ModelRegistry, ProviderFactory
from .repository import RepositoryService
from .symbols import PythonSymbolService
from .tool_registry import ToolRegistry
from .workspaces import WorkspaceRegistry


def create_workspace_registry(config: Settings) -> WorkspaceRegistry:
    """Construct a registry and validate configured workspace roots."""
    return WorkspaceRegistry(config.workspaces)


def create_repository_service(config: Settings) -> RepositoryService:
    """Construct the repository service from validated application settings."""
    registry = create_workspace_registry(config)
    policy = RepositoryPathPolicy(
        denied_patterns=config.security.denied_patterns,
        max_file_size_bytes=config.security.max_file_size_bytes,
    )
    return RepositoryService(
        registry,
        policy,
        default_tree_depth=config.security.default_tree_depth,
        max_tree_entries=config.security.max_tree_entries,
    )


def create_code_search_service(config: Settings) -> CodeSearchService:
    """Construct lexical search over a fresh secured repository service."""
    return CodeSearchService(create_repository_service(config))


def create_python_symbol_service(config: Settings) -> PythonSymbolService:
    """Construct Python AST intelligence over a fresh secured repository service."""
    return PythonSymbolService(create_repository_service(config), PythonAstParser())


def create_dependency_analysis_service(config: Settings) -> DependencyAnalysisService:
    """Construct dependency intelligence over secured repository collaborators."""
    repository = create_repository_service(config)
    return DependencyAnalysisService(repository, CodeSearchService(repository), PythonAstParser())


def create_git_command_runner(config: Settings) -> GitCommandRunner:
    """Construct the replaceable read-only Git subprocess boundary."""
    del config
    return GitCommandRunner()


def create_git_analysis_service(config: Settings) -> GitAnalysisService:
    """Construct read-only Git analysis with a shared workspace boundary."""
    registry = create_workspace_registry(config)
    policy = RepositoryPathPolicy(
        denied_patterns=config.security.denied_patterns,
        max_file_size_bytes=config.security.max_file_size_bytes,
    )
    repository = RepositoryService(
        registry,
        policy,
        default_tree_depth=config.security.default_tree_depth,
        max_tree_entries=config.security.max_tree_entries,
    )
    symbols = PythonSymbolService(repository, PythonAstParser())
    return GitAnalysisService(registry, repository, symbols, create_git_command_runner(config))


def create_model_registry(
    config: Settings,
    provider_factories: dict[str, ProviderFactory] | None = None,
) -> ModelRegistry:
    """Construct the network-free named local model registry."""
    return ModelRegistry(config.models, config.llm, provider_factories)


def create_llm_provider(config: Settings, model_name: str | None = None) -> LLMProvider:
    """Construct one lazy provider without contacting its configured server."""
    registry = create_model_registry(config)
    selected = model_name or registry.get_default_model_name()
    return registry.create_provider(selected)


def create_model_client(config: Settings) -> ModelClient:
    """Construct one-shot provider lifecycle orchestration for CLI callers."""
    return ModelClient(create_model_registry(config))


def create_mcp_client_manager(
    config: Settings,
    connections: dict[str, MCPServerConnection] | None = None,
) -> MCPClientManager:
    """Construct the process-free manager; entering its context starts enabled servers."""
    return MCPClientManager(config.mcp, connections=connections)


def create_tool_registry(
    config: Settings, discovered_tools: list[MCPToolDefinition]
) -> ToolRegistry:
    """Convert discovered MCP tools without contacting a model provider."""
    return ToolRegistry(discovered_tools, config.llm)


def create_agent_prompt_builder(config: Settings) -> AgentPromptBuilder:
    """Construct the stable prompt builder without reading a repository."""
    del config
    return AgentPromptBuilder()


def create_source_extractor(config: Settings) -> SourceExtractor:
    """Construct bounded source extraction for normalized MCP results."""
    return SourceExtractor(config.agent.max_sources)


def create_agent_runtime(config: Settings) -> AgentRuntime:
    """Construct the process- and network-free agent orchestration boundary."""
    registry = create_model_registry(config)
    workspace_names = {
        workspace.name for workspace in create_workspace_registry(config).list_workspaces()
    }
    return AgentRuntime(
        config.agent,
        config.llm,
        workspace_names,
        registry,
        lambda: create_mcp_client_manager(config),
        prompt_builder=create_agent_prompt_builder(config),
        source_extractor=create_source_extractor(config),
    )


def create_context_pack_writer(config: Settings) -> ContextPackWriter:
    """Construct context storage outside every configured analyzed workspace."""
    output = config.context.output_root.expanduser().resolve()
    for workspace in config.workspaces.values():
        root = workspace.path.expanduser().resolve()
        if output == root or root in output.parents:
            raise ContextOutputError("context output root must be outside analyzed workspaces")
    return ContextPackWriter(output)


def create_repository_context_collector(config: Settings) -> RepositoryContextCollector:
    """Construct bounded context collection over shared secured collaborators."""
    repository, search, symbols, dependencies, git = _context_services(config)
    return RepositoryContextCollector(
        repository,
        search,
        symbols,
        dependencies,
        git,
        max_files=config.context.max_files_per_pack,
        max_symbols=config.context.max_symbols_per_pack,
        recent_commit_limit=config.context.recent_commit_limit,
        max_source_references=config.context.max_source_references_per_section,
    )


def create_context_pack_generator(config: Settings) -> ContextPackGenerator:
    """Construct deterministic context generation with no import-time scanning or writes."""
    repository, search, symbols, dependencies, git = _context_services(config)
    collector = RepositoryContextCollector(
        repository,
        search,
        symbols,
        dependencies,
        git,
        max_files=config.context.max_files_per_pack,
        max_symbols=config.context.max_symbols_per_pack,
        recent_commit_limit=config.context.recent_commit_limit,
        max_source_references=config.context.max_source_references_per_section,
    )
    hash_payload: dict[str, object] = {
        "security": {
            "denied_patterns": config.security.denied_patterns,
            "max_file_size_bytes": config.security.max_file_size_bytes,
            "max_tree_entries": config.security.max_tree_entries,
            "default_tree_depth": config.security.default_tree_depth,
        },
        "context": config.context.model_dump(mode="json", exclude={"output_root"}),
    }
    return ContextPackGenerator(
        collector,
        create_context_pack_writer(config),
        repository,
        search,
        symbols,
        dependencies,
        git,
        configuration_hash=configuration_hash(hash_payload),
        max_markdown_chars=config.context.max_markdown_chars_per_file,
        include_git_history=config.context.include_git_history,
    )


def _context_services(
    config: Settings,
) -> tuple[
    RepositoryService,
    CodeSearchService,
    PythonSymbolService,
    DependencyAnalysisService,
    GitAnalysisService,
]:
    registry = create_workspace_registry(config)
    policy = RepositoryPathPolicy(
        denied_patterns=config.security.denied_patterns,
        max_file_size_bytes=config.security.max_file_size_bytes,
    )
    repository = RepositoryService(
        registry,
        policy,
        default_tree_depth=config.security.default_tree_depth,
        max_tree_entries=config.security.max_tree_entries,
    )
    search = CodeSearchService(repository)
    symbols = PythonSymbolService(repository, PythonAstParser())
    dependencies = DependencyAnalysisService(repository, search, PythonAstParser())
    git = GitAnalysisService(registry, repository, symbols, GitCommandRunner())
    return repository, search, symbols, dependencies, git
