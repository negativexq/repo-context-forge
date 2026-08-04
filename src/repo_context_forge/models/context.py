"""Typed models for deterministic repository context packs."""

from datetime import datetime
from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal, Self

from pydantic import Field, field_validator, model_validator

from .dependencies import (
    DependencyCycle,
    DependencyInventory,
    ExternalIntegration,
    InternalDependencyGraph,
)
from .git import GitChangedFile, GitCommitList, GitRepositoryState, GitStatusResult
from .repository import FileInfo, ImmutableModel, RepositoryTree
from .symbols import PythonSymbol, SymbolSearchResult

ContextArtifactKind = Literal[
    "manifest",
    "project_overview",
    "repository_map",
    "architecture",
    "development_guide",
    "current_state",
    "risks_and_debt",
    "agent_handoff",
    "symbols",
    "dependencies",
    "integrations",
    "git_state",
    "task_bundle",
]
ReferenceType = Literal[
    "file", "symbol", "dependency", "import", "git", "configuration", "inference"
]


class SourceReference(ImmutableModel):
    relative_path: str
    start_line: int | None = None
    end_line: int | None = None
    reference_type: ReferenceType
    note: str | None = None

    @field_validator("relative_path")
    @classmethod
    def validate_relative_path(cls, value: str) -> str:
        normalized = value.replace("\\", "/")
        path = PurePosixPath(normalized)
        if not value or path.is_absolute() or PureWindowsPath(value).is_absolute():
            raise ValueError("source reference paths must be repository-relative")
        if ".." in path.parts:
            raise ValueError("source reference paths must not contain traversal")
        return normalized

    @model_validator(mode="after")
    def validate_line_range(self) -> Self:
        if self.start_line is not None and self.start_line < 1:
            raise ValueError("source reference lines must be positive")
        if self.end_line is not None and self.end_line < 1:
            raise ValueError("source reference lines must be positive")
        if self.end_line is not None and self.start_line is None:
            raise ValueError("end_line requires start_line")
        if (
            self.start_line is not None
            and self.end_line is not None
            and self.end_line < self.start_line
        ):
            raise ValueError("source reference end_line must not precede start_line")
        return self


class ContextClaim(ImmutableModel):
    text: str
    confidence: Literal["high", "medium", "low"]
    is_inference: bool
    sources: list[SourceReference] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_evidence(self) -> Self:
        if self.confidence == "high" and not self.is_inference and not self.sources:
            raise ValueError("high-confidence factual claims require a source")
        return self


class ContextArtifact(ImmutableModel):
    kind: ContextArtifactKind
    relative_output_path: str
    title: str
    description: str
    content_hash: str
    generated_at: datetime
    source_count: int
    truncated: bool


class ContextPackManifest(ImmutableModel):
    schema_version: str
    generator_version: str
    workspace: str
    generated_at: datetime
    repository_head: str | None
    repository_dirty: bool | None
    configuration_hash: str
    artifacts: list[ContextArtifact] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ContextPackResult(ImmutableModel):
    workspace: str
    output_directory: str
    manifest: ContextPackManifest
    warnings: list[str] = Field(default_factory=list)


class ContextPackValidationResult(ImmutableModel):
    workspace: str
    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ContextPackFreshness(ImmutableModel):
    status: Literal[
        "fresh",
        "stale_head",
        "stale_dirty_state",
        "stale_configuration",
        "stale_generator",
        "missing",
        "invalid",
    ]
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class KeyFileSelection(ImmutableModel):
    file: FileInfo
    score: int
    reasons: list[str] = Field(default_factory=list)


class ProjectClassification(ImmutableModel):
    primary_type: str
    secondary_types: list[str] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"]
    evidence: list[SourceReference] = Field(default_factory=list)
    is_inference: bool = True


class InspectedTextFile(ImmutableModel):
    relative_path: str
    content: str
    start_line: int
    end_line: int
    truncated: bool


class RepositoryContextSnapshot(ImmutableModel):
    workspace: str
    repository_tree: RepositoryTree
    key_files: list[KeyFileSelection] = Field(default_factory=list)
    config_files: list[FileInfo] = Field(default_factory=list)
    symbols: SymbolSearchResult
    dependencies: DependencyInventory
    internal_graph: InternalDependencyGraph
    dependency_cycles: list[DependencyCycle] = Field(default_factory=list)
    integrations: list[ExternalIntegration] = Field(default_factory=list)
    classification: ProjectClassification
    git_state: GitRepositoryState | None = None
    git_status: GitStatusResult | None = None
    recent_commits: GitCommitList | None = None
    recently_changed_files: list[GitChangedFile] = Field(default_factory=list)
    recently_changed_symbols: list[PythonSymbol] = Field(default_factory=list)
    readme_excerpt: str | None = None
    readme_source: SourceReference | None = None
    environment_names: list[str] = Field(default_factory=list)
    inspected_text_files: list[InspectedTextFile] = Field(default_factory=list)
    parse_failures: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    source_reference_limit: int = 200


class TaskBundleRequest(ImmutableModel):
    name: str
    objective: str
    seed_terms: list[str] = Field(default_factory=list)
    seed_files: list[str] = Field(default_factory=list)
    max_files: int = Field(default=20, gt=0, le=200)
    max_symbols: int = Field(default=50, gt=0, le=500)
    include_dependencies: bool = True
    include_git_context: bool = True

    @field_validator("objective")
    @classmethod
    def objective_not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("task objective must not be empty")
        return value.strip()


class TaskBundleResult(ImmutableModel):
    workspace: str
    name: str
    relative_output_path: str
    selected_files: list[KeyFileSelection] = Field(default_factory=list)
    selected_symbols: list[PythonSymbol] = Field(default_factory=list)
    content_hash: str
    truncated: bool


class ContextArtifactContent(ImmutableModel):
    workspace: str
    relative_output_path: str
    content: str
    truncated: bool
