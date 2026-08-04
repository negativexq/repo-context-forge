"""Context-pack orchestration, integrity validation, freshness, and task bundles."""

# Bundle lines are kept visually aligned with their generated Markdown.
# ruff: noqa: E501

import re
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version

from pydantic import ValidationError

from repo_context_forge.core.code_search import CodeSearchService
from repo_context_forge.core.dependencies import DependencyAnalysisService
from repo_context_forge.core.exceptions import (
    ContextPackConflict,
    ContextPackNotFound,
    InvalidTaskBundle,
    RepositoryContextForgeError,
)
from repo_context_forge.core.git_analysis import GitAnalysisService
from repo_context_forge.core.repository import RepositoryService
from repo_context_forge.core.symbols import PythonSymbolService
from repo_context_forge.models import (
    ContextArtifact,
    ContextArtifactContent,
    ContextArtifactKind,
    ContextPackFreshness,
    ContextPackManifest,
    ContextPackResult,
    ContextPackValidationResult,
    KeyFileSelection,
    PythonSymbol,
    TaskBundleRequest,
    TaskBundleResult,
)

from .collector import RepositoryContextCollector
from .renderers import RenderedArtifact, render_markdown_artifacts
from .serialization import sha256_bytes, stable_json
from .writer import OWNED_ARTIFACTS, ContextPackWriter

SCHEMA_VERSION = "1.0"
_REQUIRED = OWNED_ARTIFACTS - {"manifest.json"}
_KINDS: dict[str, ContextArtifactKind] = {
    "project-overview.md": "project_overview",
    "repository-map.md": "repository_map",
    "architecture.md": "architecture",
    "development-guide.md": "development_guide",
    "current-state.md": "current_state",
    "risks-and-debt.md": "risks_and_debt",
    "agent-handoff.md": "agent_handoff",
    "symbols.json": "symbols",
    "dependencies.json": "dependencies",
    "integrations.json": "integrations",
    "git-state.json": "git_state",
}


class ContextPackGenerator:
    """Generate deterministic artifacts without modifying analyzed repositories."""

    def __init__(
        self,
        collector: RepositoryContextCollector,
        writer: ContextPackWriter,
        repository: RepositoryService,
        search: CodeSearchService,
        symbols: PythonSymbolService,
        dependencies: DependencyAnalysisService,
        git: GitAnalysisService,
        *,
        configuration_hash: str,
        max_markdown_chars: int,
        include_git_history: bool,
        clock: Callable[[], datetime] | None = None,
        generator_version: str | None = None,
    ) -> None:
        self._collector = collector
        self._writer = writer
        self._repository = repository
        self._search = search
        self._symbols = symbols
        self._dependencies = dependencies
        self._git = git
        self._configuration_hash = configuration_hash
        self._max_markdown_chars = max_markdown_chars
        self._include_git_history = include_git_history
        self._clock = clock or (lambda: datetime.now(UTC))
        self._generator_version = generator_version or _package_version()

    def generate(
        self,
        workspace: str,
        *,
        force: bool = False,
        include_git_history: bool | None = None,
    ) -> ContextPackResult:
        existing = self._optional_manifest(workspace)
        if existing is not None and existing.workspace != workspace and not force:
            raise ContextPackConflict("existing context pack belongs to another workspace")
        timestamp = self._clock()
        snapshot = self._collector.collect(
            workspace,
            include_git_history=(
                self._include_git_history if include_git_history is None else include_git_history
            ),
        )
        rendered = render_markdown_artifacts(snapshot, timestamp)
        payloads: dict[str, tuple[bytes, RenderedArtifact]] = {}
        for path, item in rendered.items():
            content, truncated = self._bound_markdown(item.content)
            payloads[path] = (
                content.encode(),
                RenderedArtifact(
                    title=item.title,
                    description=item.description,
                    content=content,
                    source_count=item.source_count,
                    truncated=item.truncated or truncated,
                ),
            )
        payloads.update(self._json_payloads(snapshot))
        self._writer.begin_generation(workspace)
        artifacts: list[ContextArtifact] = []
        for path in sorted(payloads):
            artifact_bytes, metadata = payloads[path]
            self._writer.write_artifact(workspace, path, artifact_bytes)
            artifacts.append(
                ContextArtifact(
                    kind=_KINDS[path],
                    relative_output_path=path,
                    title=metadata.title,
                    description=metadata.description,
                    content_hash=sha256_bytes(artifact_bytes),
                    generated_at=timestamp,
                    source_count=metadata.source_count,
                    truncated=metadata.truncated,
                )
            )
        state = snapshot.git_state
        manifest = ContextPackManifest(
            schema_version=SCHEMA_VERSION,
            generator_version=self._generator_version,
            workspace=workspace,
            generated_at=timestamp,
            repository_head=state.head_commit if state else None,
            repository_dirty=state.is_dirty if state and state.is_git_repository else None,
            configuration_hash=self._configuration_hash,
            artifacts=artifacts,
            warnings=snapshot.warnings,
        )
        self._writer.write_artifact(workspace, "manifest.json", stable_json(manifest))
        return ContextPackResult(
            workspace=workspace,
            output_directory=self._writer.logical_directory(workspace),
            manifest=manifest,
            warnings=snapshot.warnings,
        )

    def validate(self, workspace: str) -> ContextPackValidationResult:
        errors: list[str] = []
        try:
            manifest = self.inspect_manifest(workspace)
        except RepositoryContextForgeError as exc:
            return ContextPackValidationResult(workspace=workspace, valid=False, errors=[str(exc)])
        if manifest.schema_version != SCHEMA_VERSION:
            errors.append("unsupported context manifest schema")
        if manifest.workspace != workspace:
            errors.append("context manifest workspace does not match")
        declared = {item.relative_output_path for item in manifest.artifacts}
        missing_declarations = sorted(_REQUIRED - declared)
        if missing_declarations:
            errors.append(f"required artifacts are undeclared: {', '.join(missing_declarations)}")
        for artifact in manifest.artifacts:
            try:
                content = self._writer.artifact_bytes(workspace, artifact.relative_output_path)
            except RepositoryContextForgeError:
                errors.append(f"declared artifact is missing: {artifact.relative_output_path}")
                continue
            if sha256_bytes(content) != artifact.content_hash:
                errors.append(f"artifact hash mismatch: {artifact.relative_output_path}")
        return ContextPackValidationResult(
            workspace=workspace,
            valid=not errors,
            errors=errors,
            warnings=manifest.warnings,
        )

    def inspect_manifest(self, workspace: str) -> ContextPackManifest:
        try:
            content = self._writer.artifact_bytes(workspace, "manifest.json")
            return ContextPackManifest.model_validate_json(content)
        except ContextPackNotFound:
            raise
        except (ValidationError, ValueError) as exc:
            raise ContextPackNotFound("context manifest is malformed") from exc

    def get_freshness(self, workspace: str) -> ContextPackFreshness:
        manifest = self._optional_manifest(workspace)
        if manifest is None:
            return ContextPackFreshness(status="missing", reasons=["context manifest is missing"])
        validation = self.validate(workspace)
        if not validation.valid:
            return ContextPackFreshness(status="invalid", reasons=validation.errors)
        if manifest.generator_version != self._generator_version:
            return ContextPackFreshness(
                status="stale_generator", reasons=["generator version changed"]
            )
        if manifest.configuration_hash != self._configuration_hash:
            return ContextPackFreshness(
                status="stale_configuration", reasons=["context configuration changed"]
            )
        warnings: list[str] = []
        try:
            state = self._git.get_repository_state(workspace)
        except RepositoryContextForgeError:
            state = None
            warnings.append("Git state is unavailable; freshness is partially evaluated.")
        if state and state.is_git_repository:
            if state.head_commit != manifest.repository_head:
                return ContextPackFreshness(status="stale_head", reasons=["Git HEAD changed"])
            if state.is_dirty != manifest.repository_dirty:
                return ContextPackFreshness(
                    status="stale_dirty_state", reasons=["Git dirty state changed"]
                )
        return ContextPackFreshness(status="fresh", reasons=[], warnings=warnings)

    def list_artifacts(self, workspace: str) -> list[ContextArtifact]:
        return self.inspect_manifest(workspace).artifacts

    def read_artifact(
        self, workspace: str, artifact_name: str, *, max_chars: int = 100_000
    ) -> ContextArtifactContent:
        content, truncated = self._writer.read_artifact(
            workspace, artifact_name, max_chars=max_chars
        )
        return ContextArtifactContent(
            workspace=workspace,
            relative_output_path=artifact_name,
            content=content,
            truncated=truncated,
        )

    def create_task_bundle(self, workspace: str, request: TaskBundleRequest) -> TaskBundleResult:
        path = self._writer.bundle_path(request.name)
        terms = _task_terms(request.objective, request.seed_terms)
        scores: Counter[str] = Counter()
        reasons: dict[str, set[str]] = {}
        for seed in request.seed_files:
            info = self._repository.get_file_metadata(workspace, seed)
            if info.is_directory:
                raise InvalidTaskBundle("task seed file must be a file")
            scores[info.relative_path] += 100
            reasons.setdefault(info.relative_path, set()).add("explicit seed file")
        for term in terms:
            result = self._search.search_text(workspace, term, max_results=100)
            for match in result.matches:
                scores[match.relative_path] += 5
                reasons.setdefault(match.relative_path, set()).add(f"lexical match: {term}")
        ranked = sorted(scores, key=lambda item: (-scores[item], item))[: request.max_files]
        selected_files = [
            KeyFileSelection(
                file=self._repository.get_file_metadata(workspace, path_name),
                score=scores[path_name],
                reasons=sorted(reasons[path_name]),
            )
            for path_name in ranked
        ]
        symbol_result = self._symbols.list_symbols(workspace, max_results=2_000)
        selected_symbols = [
            item
            for item in symbol_result.symbols
            if item.location.relative_path in ranked
            or any(term.casefold() in item.name.casefold() for term in terms)
        ][: request.max_symbols]
        content = self._render_bundle(workspace, request, selected_files, selected_symbols, terms)
        content, truncated = self._bound_markdown(content)
        encoded = content.encode()
        self._writer.write_artifact(workspace, path, encoded)
        bundle_result = TaskBundleResult(
            workspace=workspace,
            name=request.name,
            relative_output_path=path,
            selected_files=selected_files,
            selected_symbols=selected_symbols,
            content_hash=sha256_bytes(encoded),
            truncated=truncated or len(scores) > request.max_files,
        )
        manifest = self._optional_manifest(workspace)
        if manifest is not None:
            bundle_artifact = ContextArtifact(
                kind="task_bundle",
                relative_output_path=path,
                title=f"Task Bundle: {request.name}",
                description="Bounded deterministic task-specific context.",
                content_hash=bundle_result.content_hash,
                generated_at=self._clock(),
                source_count=len(selected_files) + len(selected_symbols),
                truncated=bundle_result.truncated,
            )
            retained = [
                artifact for artifact in manifest.artifacts if artifact.relative_output_path != path
            ]
            updated = manifest.model_copy(
                update={
                    "artifacts": sorted(
                        [*retained, bundle_artifact],
                        key=lambda artifact: artifact.relative_output_path,
                    )
                }
            )
            self._writer.write_artifact(workspace, "manifest.json", stable_json(updated))
        return bundle_result

    def _render_bundle(
        self,
        workspace: str,
        request: TaskBundleRequest,
        files: list[KeyFileSelection],
        symbols: Sequence[PythonSymbol],
        terms: list[str],
    ) -> str:
        typed_symbols = list(symbols)
        lines = [
            "# Task Context Bundle",
            "",
            "## Objective",
            "",
            request.objective,
            "",
            "## Selected Files",
            "",
        ]
        lines.extend(
            f"- `{item.file.relative_path}` (score {item.score}): {', '.join(item.reasons)}"
            for item in files
        )
        lines.extend(["", "## Relevant Symbols", ""])
        lines.extend(
            f"- `{item.qualified_name}` [{item.kind}] - Source: {item.location.relative_path}:{item.location.start_line}-{item.location.end_line}"
            for item in typed_symbols
        )
        lines.extend(["", "## Imports and Dependencies", ""])
        for item in files:
            if item.file.suffix == ".py":
                try:
                    view = self._dependencies.get_module_dependencies(
                        workspace, item.file.relative_path
                    )
                except RepositoryContextForgeError:
                    continue
                lines.extend(
                    f"- `{edge.source_module}` -> `{edge.target_module}` - Source: {edge.source_path}:{edge.line_number}"
                    for edge in [*view.incoming, *view.outgoing]
                )
        lines.extend(["", "## Call Relationships", ""])
        for symbol in typed_symbols[:10]:
            if symbol.kind in {"function", "async_function", "method", "async_method", "property"}:
                try:
                    calls = self._symbols.get_callees(
                        workspace, symbol.qualified_name, max_results=10
                    )
                except RepositoryContextForgeError:
                    continue
                lines.extend(
                    f"- `{symbol.qualified_name}` calls `{call.symbol_name}` - Source: {call.relative_path}:{call.line_number}"
                    for call in calls.references
                )
        lines.extend(["", "## Relevant Tests", ""])
        lines.extend(
            f"- `{item.file.relative_path}`"
            for item in files
            if "test" in item.file.relative_path.lower()
        )
        lines.extend(["", "## Recent Changes", ""])
        if request.include_git_context:
            try:
                status = self._git.get_status(workspace)
                lines.extend(
                    f"- {item.status}: `{item.relative_path}`"
                    for item in status.files
                    if item.relative_path in {file.file.relative_path for file in files}
                )
            except RepositoryContextForgeError:
                lines.append("Git context was unavailable.")
        lines.extend(["", "## Suggested Inspection Order", ""])
        lines.extend(
            f"{index}. `{item.file.relative_path}` (deterministic rank: {item.score})"
            for index, item in enumerate(files, 1)
        )
        lines.extend(["", "## Sources", ""])
        lines.extend(f"- Source: {item.file.relative_path}" for item in files)
        lines.extend(
            [
                "",
                "## Retrieval Limitations",
                "",
                f"- Lexical terms: {', '.join(terms) or '(none)'}. Comments and strings may match.",
                "- Python call and import relationships are static and not type-resolved.",
                "- This bundle is an index; inspect current cited source before editing.",
            ]
        )
        return "\n".join(lines).rstrip() + "\n"

    def _json_payloads(self, snapshot: object) -> dict[str, tuple[bytes, RenderedArtifact]]:
        from repo_context_forge.models import RepositoryContextSnapshot

        assert isinstance(snapshot, RepositoryContextSnapshot)
        symbols: dict[str, object] = {
            "schema_version": SCHEMA_VERSION,
            "workspace": snapshot.workspace,
            "symbols": [
                {
                    "qualified_name": item.qualified_name,
                    "name": item.name,
                    "kind": item.kind,
                    "relative_path": item.location.relative_path,
                    "start_line": item.location.start_line,
                    "end_line": item.location.end_line,
                    "signature": item.signature,
                    "is_exported": item.is_exported,
                    "parent": item.parent,
                }
                for item in snapshot.symbols.symbols
            ],
            "parse_failures": [
                item.model_dump(mode="json") for item in snapshot.symbols.parse_failures
            ],
        }
        dependencies: dict[str, object] = {
            "schema_version": SCHEMA_VERSION,
            "workspace": snapshot.workspace,
            "external": snapshot.dependencies.model_dump(mode="json"),
            "internal_graph": snapshot.internal_graph.model_dump(mode="json"),
            "cycles": [item.model_dump(mode="json") for item in snapshot.dependency_cycles],
        }
        integrations: dict[str, object] = {
            "schema_version": SCHEMA_VERSION,
            "workspace": snapshot.workspace,
            "integrations": [item.model_dump(mode="json") for item in snapshot.integrations],
        }
        git_state: dict[str, object] = {
            "schema_version": SCHEMA_VERSION,
            "workspace": snapshot.workspace,
            "state": snapshot.git_state.model_dump(mode="json") if snapshot.git_state else None,
            "status": snapshot.git_status.model_dump(mode="json") if snapshot.git_status else None,
            "recent_commits": snapshot.recent_commits.model_dump(mode="json")
            if snapshot.recent_commits
            else None,
            "recently_changed_files": [
                item.model_dump(mode="json") for item in snapshot.recently_changed_files
            ],
        }
        values: dict[str, tuple[dict[str, object], str, str, int, bool]] = {
            "symbols.json": (
                symbols,
                "Symbols",
                "Bounded Python symbol metadata.",
                len(snapshot.symbols.symbols),
                snapshot.symbols.truncated,
            ),
            "dependencies.json": (
                dependencies,
                "Dependencies",
                "Direct declarations and static internal graph.",
                len(snapshot.dependencies.dependencies) + len(snapshot.internal_graph.edges),
                snapshot.dependencies.truncated,
            ),
            "integrations.json": (
                integrations,
                "Integrations",
                "Rule-based external integration evidence.",
                len(snapshot.integrations),
                False,
            ),
            "git-state.json": (
                git_state,
                "Git State",
                "Read-only Git state and recent metadata.",
                len(snapshot.git_status.files) if snapshot.git_status else 0,
                False,
            ),
        }
        return {
            path: (
                stable_json(value),
                RenderedArtifact(
                    title=title,
                    description=description,
                    content="",
                    source_count=count,
                    truncated=truncated,
                ),
            )
            for path, (value, title, description, count, truncated) in values.items()
        }

    def _bound_markdown(self, content: str) -> tuple[str, bool]:
        if len(content) <= self._max_markdown_chars:
            return content, False
        marker = "\n\n[Artifact truncated by configured character limit.]\n"
        return content[: self._max_markdown_chars - len(marker)] + marker, True

    def _optional_manifest(self, workspace: str) -> ContextPackManifest | None:
        try:
            return self.inspect_manifest(workspace)
        except ContextPackNotFound:
            return None


def configuration_hash(payload: dict[str, object]) -> str:
    return sha256_bytes(stable_json(payload))


def _task_terms(objective: str, seeds: list[str]) -> list[str]:
    stop = {"the", "and", "for", "with", "from", "into", "add", "new", "understand"}
    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_.-]{2,}", objective)
    return sorted({item.casefold() for item in [*tokens, *seeds] if item.casefold() not in stop})


def _package_version() -> str:
    try:
        return version("repo-context-forge")
    except PackageNotFoundError:
        from repo_context_forge import __version__

        return __version__
