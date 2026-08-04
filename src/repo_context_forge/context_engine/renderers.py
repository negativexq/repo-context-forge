"""Pure deterministic Markdown renderers for repository context snapshots."""

# Renderer strings intentionally mirror the generated Markdown lines.
# ruff: noqa: E501

import json
import re
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath

from repo_context_forge.models import RepositoryContextSnapshot, SourceReference


@dataclass(frozen=True, slots=True)
class RenderedArtifact:
    title: str
    description: str
    content: str
    source_count: int
    truncated: bool = False


def source_text(reference: SourceReference) -> str:
    if reference.start_line is None:
        return f"Source: {reference.relative_path}"
    if reference.end_line is None or reference.end_line == reference.start_line:
        return f"Source: {reference.relative_path}:{reference.start_line}"
    return f"Source: {reference.relative_path}:{reference.start_line}-{reference.end_line}"


def render_markdown_artifacts(
    snapshot: RepositoryContextSnapshot, generated_at: datetime
) -> dict[str, RenderedArtifact]:
    return {
        "project-overview.md": _overview(snapshot),
        "repository-map.md": _repository_map(snapshot),
        "architecture.md": _architecture(snapshot),
        "development-guide.md": _development(snapshot),
        "current-state.md": _current_state(snapshot),
        "risks-and-debt.md": _risks(snapshot),
        "agent-handoff.md": _handoff(snapshot, generated_at),
    }


def _overview(snapshot: RepositoryContextSnapshot) -> RenderedArtifact:
    classification = snapshot.classification
    lines = [
        "# Project Overview",
        "",
        "## Summary",
        "",
        f"Inference: This repository is classified as `{classification.primary_type}`.",
        "Evidence:",
    ]
    lines.extend(f"- {source_text(item)}" for item in classification.evidence)
    if snapshot.readme_excerpt and snapshot.readme_source:
        lines.extend(
            [
                "",
                "Repository-provided description (bounded excerpt):",
                "",
                _sanitize_excerpt(snapshot.readme_excerpt),
                "",
                source_text(snapshot.readme_source),
            ]
        )
    lines.extend(
        [
            "",
            "## Project Classification",
            "",
            f"- Primary: `{classification.primary_type}`",
            f"- Confidence: `{classification.confidence}`",
            "- This classification is an inference from deterministic evidence.",
        ]
    )
    if classification.secondary_types:
        lines.append(
            f"- Secondary: {', '.join(f'`{item}`' for item in classification.secondary_types)}"
        )
    lines.extend(["", "## Main Technologies", ""])
    dependencies = snapshot.dependencies.dependencies[: min(30, snapshot.source_reference_limit)]
    lines.extend(
        f"- `{item.name}` ({item.scope}) - {source_text(_dependency_ref(item.relative_path, item.line_number))}"
        for item in dependencies
    )
    if not dependencies:
        lines.append("No supported direct dependency declarations were detected.")
    file_count = sum(item.kind == "file" for item in snapshot.repository_tree.entries)
    directory_count = sum(item.kind == "directory" for item in snapshot.repository_tree.entries)
    lines.extend(
        [
            "",
            "## Repository Statistics",
            "",
            f"- Bounded tree files: {file_count}",
            f"- Bounded tree directories: {directory_count}",
            f"- Python symbols collected: {len(snapshot.symbols.symbols)}",
            f"- Internal import edges: {len(snapshot.internal_graph.edges)}",
            "",
            "## Key Files",
            "",
        ]
    )
    lines.extend(
        f"- `{item.file.relative_path}` (score {item.score}): {', '.join(item.reasons)}"
        for item in snapshot.key_files[: min(20, snapshot.source_reference_limit)]
    )
    lines.extend(["", "## External Integrations", ""])
    lines.extend(
        f"- {item.name} ({item.category}, {item.confidence}) - {source_text(_file_ref(item.relative_path, item.line_number))}"
        for item in snapshot.integrations[: min(30, snapshot.source_reference_limit)]
    )
    if not snapshot.integrations:
        lines.append("No supported external integration evidence was detected.")
    lines.extend(
        [
            "",
            "## Source Coverage",
            "",
            f"- Configuration files inspected: {len(snapshot.dependencies.files_inspected)}",
            f"- Python files scanned: {snapshot.symbols.files_scanned}",
            "",
            "## Known Limitations",
            "",
            "- Dependency inventory includes direct declarations only.",
            "- Python relationships are static and do not resolve dynamic imports or dispatch.",
        ]
    )
    lines.extend(f"- Warning: {warning}" for warning in snapshot.warnings)
    return _artifact(
        "Project Overview", "Deterministic project facts and classification.", lines, snapshot
    )


def _repository_map(snapshot: RepositoryContextSnapshot) -> RenderedArtifact:
    top = [item for item in snapshot.repository_tree.entries if item.depth == 1]
    directories = [item for item in snapshot.repository_tree.entries if item.kind == "directory"]
    entries = [item for item in snapshot.key_files if "entry point" in " ".join(item.reasons)]
    tests = sorted(
        {
            item.path.split("/", 1)[0]
            for item in snapshot.repository_tree.entries
            if "test" in item.path.lower()
        }
    )
    lines = ["# Repository Map", "", "## Top-Level Structure", ""]
    lines.extend(f"- `{item.path}{'/' if item.kind == 'directory' else ''}`" for item in top)
    lines.extend(["", "## Important Directories", ""])
    lines.extend(
        f"- `{item.path}/` (purpose not inferred without explicit evidence)"
        for item in directories[:40]
    )
    lines.extend(["", "## Key Files", ""])
    lines.extend(
        f"- `{item.file.relative_path}`: {', '.join(item.reasons)}"
        for item in snapshot.key_files[: snapshot.source_reference_limit]
    )
    lines.extend(["", "## Entry Points", ""])
    lines.extend(
        f"- `{item.file.relative_path}` - {source_text(_file_ref(item.file.relative_path))}"
        for item in entries
    )
    if not entries:
        lines.append("No conventional entry point was detected.")
    lines.extend(["", "## Test Layout", ""])
    lines.extend(f"- `{path}/`" for path in tests)
    if not tests:
        lines.append("No test-named path was present in the bounded tree.")
    lines.extend(["", "## Configuration and Build Files", ""])
    lines.extend(f"- `{item.relative_path}`" for item in snapshot.config_files)
    lines.extend(
        [
            "",
            "## Generated or Excluded Areas",
            "",
            "Security-denied paths and external symlink targets are excluded from analysis.",
        ]
    )
    if snapshot.repository_tree.truncated:
        lines.append("The repository tree was truncated by configured bounds.")
    return _artifact(
        "Repository Map", "Bounded repository structure and navigation index.", lines, snapshot
    )


def _architecture(snapshot: RepositoryContextSnapshot) -> RenderedArtifact:
    components = sorted({module.split(".", 1)[0] for module in snapshot.internal_graph.modules})
    lines = ["# Architecture", "", "## Detected Components", ""]
    lines.extend(f"- `{item}` (top-level static Python module/package)" for item in components)
    lines.extend(["", "## Internal Module Relationships", ""])
    lines.extend(
        f"- `{edge.source_module}` -> `{edge.target_module}` - Source: {edge.source_path}:{edge.line_number}"
        for edge in snapshot.internal_graph.edges[: snapshot.source_reference_limit]
    )
    lines.extend(["", "## External Dependencies", ""])
    lines.extend(
        f"- `{item.name}` `{item.version_specifier or '(unversioned)'}` ({item.scope}) - {source_text(_dependency_ref(item.relative_path, item.line_number))}"
        for item in snapshot.dependencies.dependencies[: snapshot.source_reference_limit]
    )
    lines.extend(["", "## External Integrations", ""])
    lines.extend(
        f"- {item.name}: {item.evidence_type}, confidence `{item.confidence}` - {source_text(_file_ref(item.relative_path, item.line_number))}"
        for item in snapshot.integrations[: snapshot.source_reference_limit]
    )
    lines.extend(["", "## Runtime and Deployment Signals", ""])
    runtime = [
        item
        for item in snapshot.key_files
        if any(
            word in " ".join(item.reasons).lower()
            for word in ("container", "compose", "entry point")
        )
    ]
    lines.extend(f"- `{item.file.relative_path}`: {', '.join(item.reasons)}" for item in runtime)
    lines.extend(["", "## Static Dependency Cycles", ""])
    lines.extend(f"- {' -> '.join(cycle.modules)}" for cycle in snapshot.dependency_cycles)
    if not snapshot.dependency_cycles:
        lines.append("No static internal import cycles were detected within analysis bounds.")
    lines.extend(
        [
            "",
            "## Architectural Inferences",
            "",
            f"Inference: The repository has a `{snapshot.classification.primary_type}` project shape.",
            "Evidence:",
        ]
    )
    lines.extend(f"- {source_text(item)}" for item in snapshot.classification.evidence)
    lines.extend(
        [
            "",
            "## Analysis Limitations",
            "",
            "- Import edges are syntax-level and do not establish runtime call flow.",
            "- Component purposes are not assigned without explicit evidence.",
        ]
    )
    return _artifact(
        "Architecture", "Static components, imports, dependencies, and evidence.", lines, snapshot
    )


def _development(snapshot: RepositoryContextSnapshot) -> RenderedArtifact:
    commands = _extract_commands(snapshot)
    lines = ["# Development Guide", "", "## Prerequisites", ""]
    if any(item.file.name == "Dockerfile" for item in snapshot.key_files):
        lines.append("- Docker is referenced by repository configuration. Source: Dockerfile")
    if any(item.file.name == "pyproject.toml" for item in snapshot.key_files):
        lines.append("- Python project metadata is present. Source: pyproject.toml")
    lines.extend(
        [
            "",
            "## Environment Setup",
            "",
            "Only repository-defined commands are listed below; they were not executed by this analysis.",
            "",
            "## Common Commands",
            "",
        ]
    )
    lines.extend(
        f"- `{command}` (unverified) - Source: {path}:{line}" for command, path, line in commands
    )
    if not commands:
        lines.append("No supported development commands were extracted.")
    lines.extend(
        [
            "",
            "## Running the Project",
            "",
            "See unverified repository-defined commands above.",
            "",
            "## Running Tests",
            "",
        ]
    )
    lines.extend(f"- `{command}` (unverified)" for command, _, _ in commands if "test" in command)
    lines.extend(["", "## Linting and Type Checking", ""])
    lines.extend(
        f"- `{command}` (unverified)"
        for command, _, _ in commands
        if any(term in command for term in ("lint", "type", "mypy", "ruff"))
    )
    lines.extend(["", "## Configuration", ""])
    lines.extend(f"- `{item.relative_path}`" for item in snapshot.config_files)
    if snapshot.environment_names:
        lines.append(
            f"- Referenced environment names: {', '.join(f'`{name}`' for name in snapshot.environment_names)}"
        )
    lines.extend(
        [
            "",
            "## Adding New Code",
            "",
            "No repository-specific procedure is emitted unless present in inspected documentation.",
            "",
            "## Source References",
            "",
        ]
    )
    lines.extend(
        f"- Source: {item.relative_path}:1-{item.end_line}"
        for item in snapshot.inspected_text_files
    )
    lines.extend(
        [
            "",
            "## Unknown or Unverified Steps",
            "",
            "All extracted commands are unverified because analyzed repository commands are never executed.",
        ]
    )
    return _artifact(
        "Development Guide",
        "Repository-defined development metadata and unverified commands.",
        lines,
        snapshot,
    )


def _current_state(snapshot: RepositoryContextSnapshot) -> RenderedArtifact:
    lines = ["# Current State", "", "## Git State", ""]
    state = snapshot.git_state
    if state and state.is_git_repository:
        lines.extend(
            [
                f"- Branch: `{state.branch or '(detached)'}`",
                f"- HEAD: `{state.head_commit or '(unavailable)'}`",
                f"- Dirty: `{state.is_dirty}`",
                f"- Detached HEAD: `{state.detached_head}`",
            ]
        )
    else:
        lines.append("Git state is unavailable for this workspace.")
    lines.extend(["", "## Working Tree Changes", ""])
    if snapshot.git_status:
        lines.extend(
            f"- {item.status} ({'staged' if item.staged else 'unstaged'}): `{item.relative_path}`"
            for item in snapshot.git_status.files
        )
    lines.extend(["", "## Recent Commits", ""])
    if snapshot.recent_commits:
        lines.extend(
            f"- `{item.short_hash}` {item.authored_at.isoformat()} {item.subject}"
            for item in snapshot.recent_commits.commits
        )
    lines.extend(["", "## Recently Changed Files", ""])
    lines.extend(
        f"- {item.change_type}: `{item.relative_path}`" for item in snapshot.recently_changed_files
    )
    lines.extend(["", "## Recently Changed Python Symbols", ""])
    lines.extend(
        f"- `{item.qualified_name}` - Source: {item.location.relative_path}:{item.location.start_line}-{item.location.end_line}"
        for item in snapshot.recently_changed_symbols
    )
    lines.extend(["", "## Analysis Warnings", ""])
    lines.extend(f"- {item}" for item in snapshot.warnings)
    return _artifact(
        "Current State", "Bounded local Git and recent-change metadata.", lines, snapshot
    )


def _risks(snapshot: RepositoryContextSnapshot) -> RenderedArtifact:
    lines = ["# Risks and Technical-Debt Signals", "", "## Static Import Cycles", ""]
    lines.extend(
        f"- Static analysis detected: {' -> '.join(item.modules)}. This should be reviewed; it is not proof of runtime failure."
        for item in snapshot.dependency_cycles
    )
    if not snapshot.dependency_cycles:
        lines.append("No static import cycles were detected within analysis bounds.")
    lines.extend(["", "## Parse Failures", ""])
    lines.extend(f"- {item}" for item in snapshot.parse_failures)
    lines.extend(
        [
            "",
            "## Oversized or Skipped Files",
            "",
            "Files denied, binary, oversized, or outside workspace containment are excluded by repository policy.",
            "",
            "## Missing or Ambiguous Project Metadata",
            "",
        ]
    )
    if snapshot.readme_source is None:
        lines.append("- No README was selected from safe repository files.")
    if not any("test" in item.path.lower() for item in snapshot.repository_tree.entries):
        lines.append("- No test-named path was detected in the bounded tree.")
    lines.extend(["", "## Dependency Signals", ""])
    lines.extend(
        f"- Unresolved static import `{item.imported_name}` - Source: {item.relative_path}:{item.line_number}"
        for item in snapshot.internal_graph.unresolved_imports
    )
    for item in snapshot.dependencies.dependencies:
        if item.version_specifier is None:
            lines.append(
                f"- Direct dependency `{item.name}` has no captured version specifier - {source_text(_dependency_ref(item.relative_path, item.line_number))}"
            )
    lines.extend(["", "## Repository State Risks", ""])
    if snapshot.git_state and snapshot.git_state.is_dirty:
        lines.append(
            "- The Git working tree is dirty; generated context may include uncommitted state."
        )
    lines.extend(
        [
            "",
            "## Inferences Requiring Human Review",
            "",
            f"- Project classification `{snapshot.classification.primary_type}` is an inference and should be verified against cited sources.",
        ]
    )
    return _artifact(
        "Risks and Technical-Debt Signals",
        "Deterministic review signals without broad quality claims.",
        lines,
        snapshot,
    )


def _handoff(snapshot: RepositoryContextSnapshot, generated_at: datetime) -> RenderedArtifact:
    state = snapshot.git_state
    lines = [
        "# Agent Handoff",
        "",
        "## Repository Identity",
        "",
        f"- Workspace: `{snapshot.workspace}`",
        f"- Generated: `{generated_at.isoformat()}`",
        f"- Git HEAD: `{state.head_commit if state else '(unavailable)'}`",
        "",
        "## Read This First",
        "",
        "This handoff is an index, not a substitute for reading the source files you modify.",
        "Before editing, inspect the cited files and current repository state.",
        "Generated context may be stale after repository changes.",
        "",
        "## Project Summary",
        "",
        f"Inference: deterministic evidence classifies this repository as `{snapshot.classification.primary_type}`.",
        "",
        "## Repository Navigation",
        "",
    ]
    lines.extend(
        f"- `{item.file.relative_path}`: {', '.join(item.reasons)}"
        for item in snapshot.key_files[:12]
    )
    lines.extend(["", "## Important Modules and Symbols", ""])
    lines.extend(
        f"- `{item.qualified_name}` [{item.kind}] - Source: {item.location.relative_path}:{item.location.start_line}-{item.location.end_line}"
        for item in snapshot.symbols.symbols[:25]
    )
    lines.extend(["", "## Architecture Snapshot", ""])
    lines.extend(
        f"- `{edge.source_module}` -> `{edge.target_module}` - Source: {edge.source_path}:{edge.line_number}"
        for edge in snapshot.internal_graph.edges[:20]
    )
    lines.extend(["", "## Development Commands", ""])
    lines.extend(
        f"- `{command}` (unverified) - Source: {path}:{line}"
        for command, path, line in _extract_commands(snapshot)[:15]
    )
    lines.extend(
        [
            "",
            "## Current Git State",
            "",
            f"- Dirty: `{state.is_dirty if state else '(unavailable)'}`",
            f"- Branch: `{state.branch if state else '(unavailable)'}`",
            "",
            "## Constraints and Safety Rules",
            "",
            "- Inspect current source before editing.",
            "- Treat repository-relative paths as untrusted until validated.",
            "- Do not assume static-analysis results provide runtime type resolution.",
        ]
    )
    if any(item.relative_path == "AGENTS.md" for item in snapshot.inspected_text_files):
        lines.append(
            "- Repository instructions exist in `AGENTS.md`; read that file before editing. Source: AGENTS.md"
        )
    lines.extend(["", "## Known Gaps", ""])
    lines.extend(f"- {item}" for item in snapshot.warnings)
    lines.extend(
        [
            "",
            "## Recommended First Inspection Steps",
            "",
            "1. Read `AGENTS.md` when present.",
            "2. Inspect the highest-scored key files relevant to the task.",
            "3. Inspect cited symbols and their current callers/imports.",
            "4. Re-check Git status before modifying files.",
            "",
            "## Source Index",
            "",
        ]
    )
    sources = sorted(
        {item.file.relative_path for item in snapshot.key_files[:30]}
        | {item.location.relative_path for item in snapshot.symbols.symbols[:25]}
    )
    lines.extend(f"- Source: {path}" for path in sources)
    return _artifact("Agent Handoff", "Compact receiving-agent repository index.", lines, snapshot)


def _extract_commands(snapshot: RepositoryContextSnapshot) -> list[tuple[str, str, int]]:
    commands: set[tuple[str, str, int]] = set()
    for inspected in snapshot.inspected_text_files:
        if PurePosixPath(inspected.relative_path).name == "Makefile":
            for number, line in enumerate(inspected.content.splitlines(), 1):
                if re.fullmatch(r"[A-Za-z0-9_.-]+:", line.strip()):
                    commands.add((f"make {line.strip()[:-1]}", inspected.relative_path, number))
        elif PurePosixPath(inspected.relative_path).name == "pyproject.toml":
            try:
                data = tomllib.loads(inspected.content)
            except tomllib.TOMLDecodeError:
                continue
            scripts = (
                data.get("project", {}).get("scripts", {})
                if isinstance(data.get("project"), dict)
                else {}
            )
            if isinstance(scripts, dict):
                for name in scripts:
                    commands.add((f"uv run {name}", inspected.relative_path, 1))
        elif PurePosixPath(inspected.relative_path).name == "package.json":
            try:
                data = json.loads(inspected.content)
            except json.JSONDecodeError:
                continue
            scripts = data.get("scripts", {}) if isinstance(data, dict) else {}
            if isinstance(scripts, dict):
                for name in scripts:
                    commands.add((f"npm run {name}", inspected.relative_path, 1))
    return sorted(commands, key=lambda item: (item[1], item[2], item[0]))


def _artifact(
    title: str, description: str, lines: list[str], snapshot: RepositoryContextSnapshot
) -> RenderedArtifact:
    content = "\n".join(lines).rstrip() + "\n"
    sources = set(re.findall(r"Source: ([^\s)]+)", content))
    return RenderedArtifact(
        title=title,
        description=description,
        content=content,
        source_count=len(sources),
        truncated=snapshot.repository_tree.truncated or snapshot.symbols.truncated,
    )


def _sanitize_excerpt(value: str) -> str:
    bounded = value[:2_000]
    return re.sub(r"/(?:Users|home|workspaces)/[^\s`]+", "[absolute path omitted]", bounded)


def _file_ref(path: str, line: int | None = None) -> SourceReference:
    return SourceReference(
        relative_path=path, start_line=line, end_line=line, reference_type="file"
    )


def _dependency_ref(path: str, line: int | None) -> SourceReference:
    return SourceReference(
        relative_path=path, start_line=line, end_line=line, reference_type="dependency"
    )
