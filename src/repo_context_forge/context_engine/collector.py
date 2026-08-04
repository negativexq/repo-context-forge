"""Bounded context evidence collection over existing deterministic services."""

from repo_context_forge.core.code_search import CodeSearchService
from repo_context_forge.core.dependencies import DependencyAnalysisService
from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.core.git_analysis import GitAnalysisService
from repo_context_forge.core.repository import RepositoryService
from repo_context_forge.core.symbols import PythonSymbolService
from repo_context_forge.models import InspectedTextFile, RepositoryContextSnapshot, SourceReference

from .selectors import classify_project, select_key_files


class RepositoryContextCollector:
    """Gather only bounded evidence required by context renderers."""

    def __init__(
        self,
        repository: RepositoryService,
        search: CodeSearchService,
        symbols: PythonSymbolService,
        dependencies: DependencyAnalysisService,
        git: GitAnalysisService,
        *,
        max_files: int,
        max_symbols: int,
        recent_commit_limit: int,
        max_source_references: int = 200,
    ) -> None:
        self._repository = repository
        self._search = search
        self._symbols = symbols
        self._dependencies = dependencies
        self._git = git
        self._max_files = max_files
        self._max_symbols = max_symbols
        self._recent_commit_limit = recent_commit_limit
        self._max_source_references = max_source_references

    def collect(
        self, workspace: str, *, include_git_history: bool = True
    ) -> RepositoryContextSnapshot:
        warnings: list[str] = []
        tree = self._repository.get_repository_tree(workspace, max_entries=self._max_files)
        if tree.truncated:
            warnings.append("Repository tree was truncated by the configured file bound.")
        files = list(self._repository.iter_repository_files(workspace))[: self._max_files]
        symbol_result = self._symbols.list_symbols(workspace, max_results=self._max_symbols)
        if symbol_result.truncated:
            warnings.append("Python symbol collection was truncated.")
        inventory = self._dependencies.get_external_dependencies(
            workspace, max_results=self._max_files
        )
        graph = self._dependencies.get_internal_dependency_graph(
            workspace, max_edges=self._max_files
        )
        cycles = self._dependencies.find_dependency_cycles(workspace)
        integrations = self._dependencies.find_external_integrations(
            workspace, max_results=self._max_files
        )
        config_files = self._search.find_config_files(workspace, limit=min(500, self._max_files))
        env = self._search.find_environment_variables(workspace, max_results=500)
        key_files = select_key_files(
            files,
            symbol_result.symbols,
            limit=min(self._max_source_references, self._max_files),
        )
        classification = classify_project(files, inventory, integrations)
        readme_excerpt: str | None = None
        readme_source: SourceReference | None = None
        readme = next(
            (item.file for item in key_files if item.file.name.startswith("README")), None
        )
        if readme is not None:
            content = self._repository.read_file(workspace, readme.relative_path, max_chars=2_000)
            readme_excerpt = content.content.strip()
            readme_source = SourceReference(
                relative_path=readme.relative_path,
                start_line=1,
                end_line=content.end_line or None,
                reference_type="file",
                note="bounded repository-provided description",
            )
        inspected_text_files: list[InspectedTextFile] = []
        inspected_names = {
            "README.md",
            "AGENTS.md",
            "Makefile",
            "pyproject.toml",
            "package.json",
            "Dockerfile",
            "compose.yml",
            "compose.yaml",
            "docker-compose.yml",
            "docker-compose.yaml",
        }
        for selection in key_files:
            if selection.file.name not in inspected_names:
                continue
            content = self._repository.read_file(
                workspace, selection.file.relative_path, max_chars=10_000
            )
            inspected_text_files.append(
                InspectedTextFile(
                    relative_path=content.relative_path,
                    content=content.content,
                    start_line=content.start_line,
                    end_line=content.end_line,
                    truncated=content.truncated,
                )
            )
        parse_failures = sorted(
            {
                *(f"{item.relative_path}: {item.message}" for item in symbol_result.parse_failures),
                *(f"{item.relative_path}: {item.message}" for item in inventory.parse_failures),
                *(f"{item.relative_path}: {item.message}" for item in graph.parse_failures),
            }
        )
        if parse_failures:
            warnings.append("Some source or dependency files could not be parsed.")
        git_state = None
        git_status = None
        commits = None
        changed_files = []
        changed_symbols = []
        try:
            git_state = self._git.get_repository_state(workspace)
            if git_state.is_git_repository:
                git_status = self._git.get_status(workspace)
                if include_git_history and git_state.head_commit:
                    commits = self._git.get_recent_commits(
                        workspace, limit=self._recent_commit_limit
                    )
                    changed_files = self._git.get_changed_files(workspace)
                    try:
                        changed_symbols = self._git.get_recently_changed_symbols(workspace)
                    except RepositoryContextForgeError:
                        warnings.append("Recently changed symbols were unavailable.")
            else:
                warnings.append("Workspace is not a Git repository top level.")
        except RepositoryContextForgeError:
            warnings.append("Optional Git analysis was unavailable.")
        return RepositoryContextSnapshot(
            workspace=workspace,
            repository_tree=tree,
            key_files=key_files,
            config_files=config_files,
            symbols=symbol_result,
            dependencies=inventory,
            internal_graph=graph,
            dependency_cycles=cycles,
            integrations=integrations,
            classification=classification,
            git_state=git_state,
            git_status=git_status,
            recent_commits=commits,
            recently_changed_files=changed_files,
            recently_changed_symbols=changed_symbols,
            readme_excerpt=readme_excerpt,
            readme_source=readme_source,
            environment_names=sorted({item.variable_name for item in env.references}),
            inspected_text_files=inspected_text_files,
            parse_failures=parse_failures,
            warnings=sorted(set(warnings)),
            source_reference_limit=self._max_source_references,
        )
