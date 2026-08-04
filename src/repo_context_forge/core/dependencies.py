"""Deterministic dependency inventories, Python import graphs, and integration evidence."""

import posixpath
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import Literal

from repo_context_forge.models import (
    DependencyCycle,
    DependencyInventory,
    DependencyParseFailure,
    DependencyUsageResult,
    ExternalDependency,
    ExternalIntegration,
    IntegrationCategory,
    InternalDependencyGraph,
    InternalModuleDependency,
    ModuleDependencyGraph,
    UnresolvedImport,
)
from repo_context_forge.parsing import (
    ParsedPythonModule,
    PythonAstParser,
    normalize_dependency_name,
    parse_dependency_file,
)

from .code_search import CodeSearchService
from .exceptions import (
    DependencyNotFound,
    InvalidRepositoryLimit,
    PythonSourceParseError,
    RepositoryContextForgeError,
)
from .repository import RepositoryService

_MANIFEST_NAMES = {
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "package.json",
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
}

_INTEGRATION_RULES: dict[str, tuple[str, IntegrationCategory]] = {
    "psycopg": ("PostgreSQL", "database"),
    "psycopg2": ("PostgreSQL", "database"),
    "asyncpg": ("PostgreSQL", "database"),
    "postgres": ("PostgreSQL", "database"),
    "postgresql": ("PostgreSQL", "database"),
    "redis": ("Redis", "cache"),
    "kafka-python": ("Kafka", "message_broker"),
    "confluent-kafka": ("Kafka", "message_broker"),
    "kafka": ("Kafka", "message_broker"),
    "boto3": ("AWS", "cloud"),
    "botocore": ("AWS", "cloud"),
    "prometheus-client": ("Prometheus", "observability"),
    "prometheus": ("Prometheus", "observability"),
    "opentelemetry": ("OpenTelemetry", "observability"),
    "fastapi": ("FastAPI", "web_framework"),
    "flask": ("Flask", "web_framework"),
    "django": ("Django", "web_framework"),
    "mlflow": ("MLflow", "ml_ai"),
    "ollama": ("Ollama", "ml_ai"),
}

type EvidenceType = Literal[
    "dependency", "import", "configuration", "docker_image", "compose_service", "code_reference"
]
type Confidence = Literal["high", "medium", "low"]


class DependencyAnalysisService:
    """Analyze declarations and imports without executing repository code."""

    def __init__(
        self,
        repository: RepositoryService,
        search: CodeSearchService,
        parser: PythonAstParser,
    ) -> None:
        self._repository = repository
        self._search = search
        self._parser = parser

    def get_external_dependencies(
        self,
        workspace: str,
        *,
        include_development: bool = True,
        max_results: int = 1_000,
    ) -> DependencyInventory:
        self._positive(max_results, "dependency result limit")
        dependencies: list[ExternalDependency] = []
        failures: list[DependencyParseFailure] = []
        inspected: list[str] = []
        visited: set[str] = set()
        for path in self._manifest_paths(workspace):
            self._parse_manifest_recursive(
                workspace, path, visited, dependencies, failures, inspected, stack=()
            )
        if not include_development:
            dependencies = [
                item for item in dependencies if item.scope not in {"development", "test"}
            ]
        dependencies.sort(
            key=lambda item: (
                item.normalized_name,
                item.scope,
                item.relative_path,
                item.line_number or 0,
                item.version_specifier or "",
            )
        )
        unique: list[ExternalDependency] = []
        seen: set[tuple[object, ...]] = set()
        for item in dependencies:
            key = (
                item.normalized_name,
                item.version_specifier,
                item.scope,
                item.source_kind,
                item.relative_path,
                item.line_number,
                item.group,
            )
            if key not in seen:
                seen.add(key)
                unique.append(item)
        return DependencyInventory(
            workspace=workspace,
            dependencies=unique[:max_results],
            files_inspected=sorted(set(inspected)),
            parse_failures=sorted(
                failures, key=lambda item: (item.relative_path, item.line_number or 0)
            ),
            truncated=len(unique) > max_results,
        )

    def get_internal_dependency_graph(
        self, workspace: str, *, max_edges: int = 5_000
    ) -> InternalDependencyGraph:
        self._positive(max_edges, "dependency edge limit")
        parsed, failures = self._python_modules(workspace)
        module_paths = {module.module_name: module.relative_path for module in parsed}
        edges: list[InternalModuleDependency] = []
        unresolved: list[UnresolvedImport] = []
        for module in parsed:
            for imported in module.imports:
                targets, unresolved_item = self._resolve_import(module, imported, module_paths)
                if unresolved_item is not None:
                    unresolved.append(unresolved_item)
                for target in targets:
                    if target == module.module_name:
                        continue
                    import_type: Literal["import", "from_import", "relative_import"] = (
                        "relative_import"
                        if imported.level
                        else ("from_import" if imported.imported_names else "import")
                    )
                    edges.append(
                        InternalModuleDependency(
                            source_module=module.module_name,
                            target_module=target,
                            source_path=module.relative_path,
                            line_number=imported.line_number,
                            import_type=import_type,
                        )
                    )
        unique_edges = sorted(
            {
                (
                    edge.source_module,
                    edge.target_module,
                    edge.source_path,
                    edge.import_type,
                ): edge
                for edge in edges
            }.values(),
            key=lambda edge: (
                edge.source_module,
                edge.target_module,
                edge.source_path,
                edge.line_number,
            ),
        )
        if len(unique_edges) > max_edges:
            unique_edges = unique_edges[:max_edges]
        return InternalDependencyGraph(
            workspace=workspace,
            modules=sorted(module_paths),
            edges=unique_edges,
            unresolved_imports=sorted(
                unresolved,
                key=lambda item: (item.source_module, item.imported_name, item.line_number),
            ),
            parse_failures=failures,
        )

    def find_dependency_cycles(
        self, workspace: str, *, max_cycles: int = 100
    ) -> list[DependencyCycle]:
        self._positive(max_cycles, "cycle result limit")
        graph = self.get_internal_dependency_graph(workspace)
        adjacency: dict[str, set[str]] = {module: set() for module in graph.modules}
        edge_map: dict[tuple[str, str], InternalModuleDependency] = {}
        for edge in graph.edges:
            adjacency.setdefault(edge.source_module, set()).add(edge.target_module)
            edge_map.setdefault((edge.source_module, edge.target_module), edge)
        canonical: dict[tuple[str, ...], DependencyCycle] = {}

        def visit(start: str, current: str, path: list[str], active: set[str]) -> None:
            if len(canonical) >= max_cycles:
                return
            for target in sorted(adjacency.get(current, set())):
                if target == start and len(path) > 1:
                    cycle = path[:]
                    rotations = [
                        tuple(cycle[index:] + cycle[:index]) for index in range(len(cycle))
                    ]
                    key = min(rotations)
                    if key not in canonical:
                        pairs = list(zip(cycle, cycle[1:] + cycle[:1], strict=True))
                        canonical[key] = DependencyCycle(
                            modules=[*key, key[0]],
                            supporting_edges=[edge_map[pair] for pair in pairs],
                        )
                elif target not in active and target >= start:
                    visit(start, target, [*path, target], {*active, target})

        for module in sorted(adjacency):
            visit(module, module, [module], {module})
            if len(canonical) >= max_cycles:
                break
        return [canonical[key] for key in sorted(canonical)][:max_cycles]

    def find_external_integrations(
        self, workspace: str, *, max_results: int = 500
    ) -> list[ExternalIntegration]:
        self._positive(max_results, "integration result limit")
        results: list[ExternalIntegration] = []
        inventory = self.get_external_dependencies(workspace, max_results=max_results * 4)
        for dependency in inventory.dependencies:
            rule = self._integration_rule(dependency.normalized_name)
            if rule:
                results.append(
                    self._integration(
                        dependency.relative_path,
                        dependency.line_number,
                        dependency.name,
                        "dependency",
                        "high",
                        rule,
                    )
                )
        modules, _ = self._python_modules(workspace)
        for module in modules:
            for imported in module.imports:
                token = imported.module.split(".", 1)[0]
                rule = self._integration_rule(normalize_dependency_name(token))
                if rule:
                    results.append(
                        self._integration(
                            module.relative_path,
                            imported.line_number,
                            imported.module,
                            "import",
                            "high",
                            rule,
                        )
                    )
        for path in self._manifest_paths(workspace):
            parsed = parse_dependency_file(path, self._read(workspace, path))
            for signal in parsed.infrastructure:
                rule = self._integration_rule(
                    normalize_dependency_name(signal.value.split(":", 1)[0])
                )
                if rule:
                    evidence_type: EvidenceType = (
                        "docker_image" if signal.kind == "docker_image" else "compose_service"
                    )
                    results.append(
                        self._integration(
                            path,
                            signal.line_number,
                            signal.value,
                            evidence_type,
                            "high" if signal.kind == "docker_image" else "medium",
                            rule,
                        )
                    )
            if PurePosixPath(path).name == "Dockerfile":
                results.append(
                    ExternalIntegration(
                        name="Docker",
                        category="container",
                        evidence_type="configuration",
                        relative_path=path,
                        evidence="Dockerfile",
                        confidence="high",
                    )
                )
        for info in self._repository.iter_repository_files(
            workspace, include_patterns=["**/*.yaml", "**/*.yml"]
        ):
            if info.relative_path.startswith(".github/workflows/"):
                results.append(
                    ExternalIntegration(
                        name="GitHub Actions",
                        category="ci_cd",
                        evidence_type="configuration",
                        relative_path=info.relative_path,
                        evidence="workflow file",
                        confidence="high",
                    )
                )
            for line_number, line in self._repository.iter_file_lines(
                workspace, info.relative_path
            ):
                if line.strip().startswith("kind:") and "Kubernetes" not in {
                    item.name for item in results if item.relative_path == info.relative_path
                }:
                    results.append(
                        ExternalIntegration(
                            name="Kubernetes",
                            category="orchestration",
                            evidence_type="configuration",
                            relative_path=info.relative_path,
                            line_number=line_number,
                            evidence=line.strip()[:200],
                            confidence="medium",
                        )
                    )
                    break
        unique = {
            (
                item.name,
                item.evidence_type,
                item.relative_path,
                item.line_number,
                item.evidence,
            ): item
            for item in results
        }
        return sorted(
            unique.values(),
            key=lambda item: (item.name, item.relative_path, item.line_number or 0, item.evidence),
        )[:max_results]

    def get_module_dependencies(self, workspace: str, module_or_path: str) -> ModuleDependencyGraph:
        graph = self.get_internal_dependency_graph(workspace)
        module = (
            self._parser.module_name(module_or_path)
            if module_or_path.endswith(".py")
            else module_or_path
        )
        if module not in graph.modules:
            raise DependencyNotFound("Python module was not found")
        return ModuleDependencyGraph(
            workspace=workspace,
            module=module,
            incoming=[edge for edge in graph.edges if edge.target_module == module],
            outgoing=[edge for edge in graph.edges if edge.source_module == module],
        )

    def find_dependency_usage(
        self, workspace: str, dependency_name: str, *, max_results: int = 300
    ) -> DependencyUsageResult:
        self._positive(max_results, "dependency usage limit")
        normalized = normalize_dependency_name(dependency_name)
        declarations = [
            item
            for item in self.get_external_dependencies(workspace, max_results=5_000).dependencies
            if item.normalized_name == normalized
        ]
        usages = self._search.find_references(workspace, dependency_name, max_results=max_results)
        return DependencyUsageResult(declarations=declarations, usages=usages)

    def _manifest_paths(self, workspace: str) -> Iterator[str]:
        for info in self._repository.iter_repository_files(workspace):
            name = info.name
            if (
                name in _MANIFEST_NAMES
                or (name.startswith("requirements-") and name.endswith(".txt"))
                or name == "requirements.txt"
            ):
                yield info.relative_path

    def _parse_manifest_recursive(
        self,
        workspace: str,
        path: str,
        visited: set[str],
        dependencies: list[ExternalDependency],
        failures: list[DependencyParseFailure],
        inspected: list[str],
        stack: tuple[str, ...],
    ) -> None:
        if path in stack:
            failures.append(
                DependencyParseFailure(
                    relative_path=path, message="requirements include cycle detected"
                )
            )
            return
        if path in visited:
            return
        try:
            content = self._read(workspace, path)
        except RepositoryContextForgeError:
            failures.append(
                DependencyParseFailure(
                    relative_path=path,
                    message="included requirements file is unavailable or denied",
                )
            )
            return
        visited.add(path)
        inspected.append(path)
        parsed = parse_dependency_file(path, content)
        dependencies.extend(parsed.dependencies)
        failures.extend(parsed.failures)
        parent = PurePosixPath(path).parent
        for reference in parsed.references:
            if reference.constraint:
                continue
            target = posixpath.normpath((parent / reference.target).as_posix())
            self._parse_manifest_recursive(
                workspace, target, visited, dependencies, failures, inspected, (*stack, path)
            )

    def _python_modules(
        self, workspace: str
    ) -> tuple[list[ParsedPythonModule], list[DependencyParseFailure]]:
        modules: list[ParsedPythonModule] = []
        failures: list[DependencyParseFailure] = []
        for info in self._repository.iter_repository_files(workspace, allowed_suffixes={".py"}):
            try:
                modules.append(
                    self._parser.parse(
                        workspace, info.relative_path, self._read(workspace, info.relative_path)
                    )
                )
            except PythonSourceParseError as exc:
                failures.append(
                    DependencyParseFailure(relative_path=info.relative_path, message=str(exc))
                )
        modules.sort(key=lambda module: module.module_name)
        return modules, failures

    def _resolve_import(
        self, source: ParsedPythonModule, imported: object, module_paths: dict[str, str]
    ) -> tuple[list[str], UnresolvedImport | None]:
        from repo_context_forge.models import ModuleImport

        assert isinstance(imported, ModuleImport)
        if imported.level:
            package = (
                source.module_name
                if source.relative_path.endswith("/__init__.py")
                else source.module_name.rpartition(".")[0]
            )
            parts = package.split(".") if package else []
            remove = imported.level - 1
            if remove > len(parts):
                return [], UnresolvedImport(
                    source_module=source.module_name,
                    imported_name=f"{'.' * imported.level}{imported.module}",
                    relative_path=source.relative_path,
                    line_number=imported.line_number,
                    reason="relative import escapes known package",
                )
            base = ".".join(
                [*parts[: len(parts) - remove], *([imported.module] if imported.module else [])]
            )
        else:
            base = imported.module
        named_candidates = [f"{base}.{name}" for name in imported.imported_names]
        targets = [candidate for candidate in named_candidates if candidate in module_paths]
        if not targets and base in module_paths:
            targets = [base]
        if not targets:
            prefix = next(
                (
                    name
                    for name in sorted(module_paths, key=len, reverse=True)
                    if base == name or base.startswith(f"{name}.")
                ),
                None,
            )
            if prefix:
                targets = [prefix]
        if imported.level and not targets:
            return [], UnresolvedImport(
                source_module=source.module_name,
                imported_name=f"{'.' * imported.level}{imported.module}",
                relative_path=source.relative_path,
                line_number=imported.line_number,
                reason="relative import target is not an internal module",
            )
        return sorted(set(targets)), None

    @staticmethod
    def _integration(
        path: str,
        line: int | None,
        evidence: str,
        evidence_type: EvidenceType,
        confidence: Confidence,
        rule: tuple[str, IntegrationCategory],
    ) -> ExternalIntegration:
        return ExternalIntegration(
            name=rule[0],
            category=rule[1],
            evidence_type=evidence_type,
            relative_path=path,
            line_number=line,
            evidence=evidence[:200],
            confidence=confidence,
        )

    @staticmethod
    def _integration_rule(token: str) -> tuple[str, IntegrationCategory] | None:
        for key, rule in _INTEGRATION_RULES.items():
            if token == key or token.startswith(f"{key}-") or key in token.split("/"):
                return rule
        return None

    def _read(self, workspace: str, path: str) -> str:
        return "".join(line for _, line in self._repository.iter_file_lines(workspace, path))

    @staticmethod
    def _positive(value: int, label: str) -> None:
        if value <= 0:
            raise InvalidRepositoryLimit(f"{label} must be positive")
