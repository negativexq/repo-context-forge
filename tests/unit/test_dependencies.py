"""Dependency service tests over temporary secured repositories."""

from pathlib import Path

from repo_context_forge.config import Settings, WorkspaceConfig
from repo_context_forge.core.factories import create_dependency_analysis_service


def _service(root: Path):  # type: ignore[no-untyped-def]
    config = Settings(workspaces={"repo": WorkspaceConfig(path=root)})
    return create_dependency_analysis_service(config)


def test_inventory_follows_nested_requirements_and_reports_cycle(tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_text("requests>=2\n-r req/base.txt\n", encoding="utf-8")
    (tmp_path / "req").mkdir()
    (tmp_path / "req/base.txt").write_text("redis==5\n-r ../requirements.txt\n", encoding="utf-8")
    result = _service(tmp_path).get_external_dependencies("repo")
    assert [item.name for item in result.dependencies] == ["redis", "requests"]
    assert result.files_inspected == ["req/base.txt", "requirements.txt"]
    assert any("cycle" in failure.message for failure in result.parse_failures)


def test_requirements_traversal_and_denied_include_are_reported(tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_text("-r ../outside.txt\n-r .env\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=value\n", encoding="utf-8")
    result = _service(tmp_path).get_external_dependencies("repo")
    assert len(result.parse_failures) == 2
    assert all("unavailable or denied" in item.message for item in result.parse_failures)


def test_internal_graph_absolute_relative_dedup_and_module_view(tmp_path: Path) -> None:
    package = tmp_path / "src/pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "a.py").write_text("from pkg import b\nfrom pkg import b\n", encoding="utf-8")
    (package / "b.py").write_text("from . import a\nimport requests\n", encoding="utf-8")
    service = _service(tmp_path)
    graph = service.get_internal_dependency_graph("repo")
    assert [(edge.source_module, edge.target_module) for edge in graph.edges] == [
        ("pkg.a", "pkg.b"),
        ("pkg.b", "pkg.a"),
    ]
    cycles = service.find_dependency_cycles("repo")
    assert cycles[0].modules == ["pkg.a", "pkg.b", "pkg.a"]
    view = service.get_module_dependencies("repo", "src/pkg/a.py")
    assert [edge.source_module for edge in view.incoming] == ["pkg.b"]
    assert [edge.target_module for edge in view.outgoing] == ["pkg.b"]


def test_parse_failure_and_unresolved_relative_import(tmp_path: Path) -> None:
    (tmp_path / "good.py").write_text("from .missing import value\n", encoding="utf-8")
    (tmp_path / "bad.py").write_text("def broken(:\n", encoding="utf-8")
    graph = _service(tmp_path).get_internal_dependency_graph("repo")
    assert graph.parse_failures[0].relative_path == "bad.py"
    assert graph.unresolved_imports[0].relative_path == "good.py"


def test_integrations_are_source_grounded_and_values_are_not_exposed(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies=["fastapi", "psycopg>=3", "prometheus-client"]\n',
        encoding="utf-8",
    )
    (tmp_path / "compose.yml").write_text(
        "services:\n  cache:\n    image: redis:7\n    environment:\n      TOKEN: super-secret\n",
        encoding="utf-8",
    )
    workflow = tmp_path / ".github/workflows"
    workflow.mkdir(parents=True)
    (workflow / "ci.yml").write_text("name: CI\n", encoding="utf-8")
    integrations = _service(tmp_path).find_external_integrations("repo")
    assert {item.name for item in integrations} >= {
        "FastAPI",
        "PostgreSQL",
        "Prometheus",
        "Redis",
        "GitHub Actions",
    }
    assert "super-secret" not in " ".join(item.evidence for item in integrations)
