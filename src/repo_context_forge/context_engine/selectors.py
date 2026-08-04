"""Deterministic key-file selection and project classification rules."""

from collections import Counter
from pathlib import PurePosixPath

from repo_context_forge.models import (
    DependencyInventory,
    ExternalIntegration,
    FileInfo,
    KeyFileSelection,
    ProjectClassification,
    PythonSymbol,
    SourceReference,
)

_HIGH_VALUE: dict[str, tuple[int, str]] = {
    "README.md": (100, "primary repository documentation"),
    "AGENTS.md": (98, "coding-agent instructions"),
    "CONTRIBUTING.md": (90, "contributor documentation"),
    "CHANGELOG.md": (75, "change history documentation"),
    "LICENSE": (65, "license metadata"),
    "pyproject.toml": (95, "Python project manifest"),
    "package.json": (95, "JavaScript project manifest"),
    "Dockerfile": (90, "container build definition"),
    "docker-compose.yml": (90, "Compose definition"),
    "docker-compose.yaml": (90, "Compose definition"),
    "compose.yml": (90, "Compose definition"),
    "compose.yaml": (90, "Compose definition"),
    "Makefile": (85, "development command definition"),
    "Taskfile.yml": (85, "development command definition"),
    "justfile": (85, "development command definition"),
    "manage.py": (90, "common application entry point"),
}


def select_key_files(
    files: list[FileInfo], symbols: list[PythonSymbol], *, limit: int = 50
) -> list[KeyFileSelection]:
    """Score high-value files; size is intentionally not a score input."""
    symbol_counts = Counter(
        symbol.location.relative_path for symbol in symbols if symbol.is_exported
    )
    selections: list[KeyFileSelection] = []
    for file in files:
        path = file.relative_path
        name = file.name
        score = 0
        reasons: list[str] = []
        if name in _HIGH_VALUE:
            value, reason = _HIGH_VALUE[name]
            score += value
            reasons.append(reason)
        elif name.startswith("README"):
            score += 95
            reasons.append("repository documentation")
        if name.startswith("config.example.") or name == ".env.example":
            score += 80
            reasons.append("safe configuration example")
        if path in {"setup.py", "setup.cfg", "tox.ini", "pytest.ini", "mypy.ini", "ruff.toml"}:
            score += 75
            reasons.append("project tooling configuration")
        if path.startswith(".github/workflows/"):
            score += 75
            reasons.append("CI workflow")
        if _is_entry_point(path):
            score += 90
            reasons.append("conventional application entry point")
        count = symbol_counts[path]
        if count:
            score += min(60, count * 5)
            reasons.append(f"defines {count} exported Python symbol(s)")
        if score:
            selections.append(KeyFileSelection(file=file, score=score, reasons=sorted(reasons)))
    return sorted(selections, key=lambda item: (-item.score, item.file.relative_path))[:limit]


def classify_project(
    files: list[FileInfo],
    dependencies: DependencyInventory,
    integrations: list[ExternalIntegration],
) -> ProjectClassification:
    """Classify repository shape from explicit, source-grounded rules."""
    paths = {file.relative_path for file in files}
    names = {item.normalized_name for item in dependencies.dependencies}
    evidence: dict[str, list[SourceReference]] = {}

    def add(kind: str, path: str, reference_type: str = "configuration") -> None:
        evidence.setdefault(kind, []).append(
            SourceReference(relative_path=path, reference_type=reference_type)  # type: ignore[arg-type]
        )

    if "pyproject.toml" in paths or any(path.endswith(".py") for path in paths):
        add(
            "python_library",
            "pyproject.toml"
            if "pyproject.toml" in paths
            else next(path for path in sorted(paths) if path.endswith(".py")),
        )
    if names & {"fastapi", "flask", "django"}:
        dependency = next(
            item
            for item in dependencies.dependencies
            if item.normalized_name in {"fastapi", "flask", "django"}
        )
        add("python_service", dependency.relative_path, "dependency")
    if any(_is_entry_point(path) for path in paths):
        add("cli_application", next(path for path in sorted(paths) if _is_entry_point(path)))
    if "package.json" in paths:
        add("javascript_application", "package.json")
    if any(
        path in paths
        for path in {
            "Dockerfile",
            "compose.yml",
            "compose.yaml",
            "docker-compose.yml",
            "docker-compose.yaml",
        }
    ):
        add(
            "infrastructure_project",
            next(
                path
                for path in sorted(paths)
                if PurePosixPath(path).name
                in {
                    "Dockerfile",
                    "compose.yml",
                    "compose.yaml",
                    "docker-compose.yml",
                    "docker-compose.yaml",
                }
            ),
        )
    if any(item.category == "ml_ai" for item in integrations):
        item = next(item for item in integrations if item.category == "ml_ai")
        add("ml_ai_project", item.relative_path, "dependency")
    if any("pipeline" in path.lower() or "dag" in PurePosixPath(path).parts for path in paths):
        path = next(
            path
            for path in sorted(paths)
            if "pipeline" in path.lower() or "dag" in PurePosixPath(path).parts
        )
        add("data_pipeline", path)
    kinds = sorted(evidence)
    if "python_library" in kinds and "javascript_application" in kinds:
        primary = "mixed"
        combined = [reference for kind in kinds for reference in evidence[kind]]
    elif "python_service" in kinds:
        primary, combined = "python_service", evidence["python_service"]
    elif kinds:
        primary, combined = kinds[0], evidence[kinds[0]]
    else:
        primary, combined = "unknown", []
    secondary = [kind for kind in kinds if kind != primary]
    unique = {(item.relative_path, item.reference_type): item for item in combined}
    return ProjectClassification(
        primary_type=primary,
        secondary_types=secondary,
        confidence="high" if len(unique) >= 2 else "medium" if unique else "low",
        evidence=sorted(unique.values(), key=lambda item: item.relative_path),
        is_inference=True,
    )


def _is_entry_point(path: str) -> bool:
    return (
        path == "manage.py"
        or path.endswith("/__main__.py")
        or path in {"main.py", "app.py", "src/main.py", "src/app.py", "app/main.py"}
        or (path.startswith("src/") and path.endswith(("/main.py", "/app.py")))
    )
