"""Typed results for deterministic dependency intelligence."""

from typing import Literal

from pydantic import Field

from .repository import ImmutableModel
from .search import SearchResult

DependencyScope = Literal["runtime", "development", "optional", "build", "test", "unknown"]
DependencySourceKind = Literal[
    "pyproject",
    "requirements",
    "setup_py",
    "setup_cfg",
    "package_json",
    "docker",
    "compose",
    "python_import",
    "unknown",
]
IntegrationCategory = Literal[
    "database",
    "message_broker",
    "cache",
    "object_storage",
    "cloud",
    "observability",
    "web_framework",
    "ml_ai",
    "authentication",
    "container",
    "orchestration",
    "ci_cd",
    "external_api",
    "unknown",
]


class ExternalDependency(ImmutableModel):
    name: str
    normalized_name: str
    version_specifier: str | None = None
    scope: DependencyScope
    source_kind: DependencySourceKind
    relative_path: str
    line_number: int | None = None
    group: str | None = None


class DependencyParseFailure(ImmutableModel):
    relative_path: str
    line_number: int | None = None
    message: str


class DependencyInventory(ImmutableModel):
    workspace: str
    dependencies: list[ExternalDependency] = Field(default_factory=list)
    files_inspected: list[str] = Field(default_factory=list)
    parse_failures: list[DependencyParseFailure] = Field(default_factory=list)
    truncated: bool = False


class InternalModuleDependency(ImmutableModel):
    source_module: str
    target_module: str
    source_path: str
    line_number: int
    import_type: Literal["import", "from_import", "relative_import"]


class UnresolvedImport(ImmutableModel):
    source_module: str
    imported_name: str
    relative_path: str
    line_number: int
    reason: str


class InternalDependencyGraph(ImmutableModel):
    workspace: str
    modules: list[str] = Field(default_factory=list)
    edges: list[InternalModuleDependency] = Field(default_factory=list)
    unresolved_imports: list[UnresolvedImport] = Field(default_factory=list)
    parse_failures: list[DependencyParseFailure] = Field(default_factory=list)


class ModuleDependencyGraph(ImmutableModel):
    workspace: str
    module: str
    incoming: list[InternalModuleDependency] = Field(default_factory=list)
    outgoing: list[InternalModuleDependency] = Field(default_factory=list)


class DependencyCycle(ImmutableModel):
    modules: list[str] = Field(default_factory=list)
    supporting_edges: list[InternalModuleDependency] = Field(default_factory=list)


class ExternalIntegration(ImmutableModel):
    name: str
    category: IntegrationCategory
    evidence_type: Literal[
        "dependency",
        "import",
        "configuration",
        "docker_image",
        "compose_service",
        "code_reference",
    ]
    relative_path: str
    line_number: int | None = None
    evidence: str
    confidence: Literal["high", "medium", "low"]


class DependencyUsageResult(ImmutableModel):
    declarations: list[ExternalDependency] = Field(default_factory=list)
    usages: SearchResult
