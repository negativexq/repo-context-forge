from datetime import UTC, datetime
from pathlib import Path

from repo_context_forge.config import Settings, WorkspaceConfig
from repo_context_forge.context_engine import (
    ContextPackGenerator,
    ContextPackWriter,
    RepositoryContextCollector,
)
from repo_context_forge.core.factories import (
    create_code_search_service,
    create_dependency_analysis_service,
    create_git_analysis_service,
    create_python_symbol_service,
    create_repository_service,
)
from repo_context_forge.models import TaskBundleRequest

FIXED = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def _generator(
    repository: Path,
    output: Path,
    *,
    config_hash: str = "fixed-config",
    generator_version: str = "test-version",
) -> ContextPackGenerator:
    config = Settings(workspaces={"repo": WorkspaceConfig(path=repository)})
    repo = create_repository_service(config)
    search = create_code_search_service(config)
    symbols = create_python_symbol_service(config)
    dependencies = create_dependency_analysis_service(config)
    git = create_git_analysis_service(config)
    collector = RepositoryContextCollector(
        repo,
        search,
        symbols,
        dependencies,
        git,
        max_files=500,
        max_symbols=500,
        recent_commit_limit=5,
        max_source_references=50,
    )
    return ContextPackGenerator(
        collector,
        ContextPackWriter(output),
        repo,
        search,
        symbols,
        dependencies,
        git,
        configuration_hash=config_hash,
        max_markdown_chars=100_000,
        include_git_history=True,
        clock=lambda: FIXED,
        generator_version=generator_version,
    )


def _repository(root: Path) -> None:
    (root / "src/demo").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "README.md").write_text("# Demo\nA deterministic fixture.\n", encoding="utf-8")
    (root / "AGENTS.md").write_text("Inspect source before editing.\n", encoding="utf-8")
    (root / "pyproject.toml").write_text(
        '[project]\nname="demo"\ndependencies=["fastapi>=1", "redis"]\n'
        '[project.scripts]\ndemo="demo.main:main"\n',
        encoding="utf-8",
    )
    (root / "Makefile").write_text("test:\n\tpytest\n\nlint:\n\truff check .\n", encoding="utf-8")
    (root / "src/demo/main.py").write_text(
        "from demo.service import Service\n\ndef main():\n    return Service()\n", encoding="utf-8"
    )
    (root / "src/demo/service.py").write_text(
        "class Service:\n    def run(self):\n        return 'ok'\n", encoding="utf-8"
    )
    (root / "tests/test_service.py").write_text(
        "from demo.service import Service\n\ndef test_service():\n    assert Service()\n",
        encoding="utf-8",
    )
    (root / ".env").write_text("SECRET=must-not-appear\n", encoding="utf-8")


def test_generate_validate_determinism_and_required_content(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    output = tmp_path / "output"
    repository.mkdir()
    _repository(repository)
    generator = _generator(repository, output)
    result = generator.generate("repo")
    required = {
        "project-overview.md",
        "repository-map.md",
        "architecture.md",
        "development-guide.md",
        "current-state.md",
        "risks-and-debt.md",
        "agent-handoff.md",
        "symbols.json",
        "dependencies.json",
        "integrations.json",
        "git-state.json",
    }
    directory = output / "repo"
    assert required <= {item.name for item in directory.iterdir()}
    assert (directory / "manifest.json").is_file()
    assert generator.validate("repo").valid is True
    first = {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()}
    generator.generate("repo")
    second = {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()}
    assert first == second
    assert result.output_directory == "output/repo"
    combined = b"".join(second.values())
    assert str(tmp_path).encode() not in combined
    assert b"must-not-appear" not in combined
    assert b"This handoff is an index" in second["agent-handoff.md"]
    assert b"Inference:" in second["project-overview.md"]


def test_validation_detects_modification_and_freshness_non_git(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    _repository(repository)
    generator = _generator(repository, tmp_path / "output")
    generator.generate("repo")
    assert generator.get_freshness("repo").status == "fresh"
    artifact = tmp_path / "output/repo/architecture.md"
    artifact.write_text("changed", encoding="utf-8")
    validation = generator.validate("repo")
    assert validation.valid is False
    assert "hash mismatch" in validation.errors[0]
    assert generator.get_freshness("repo").status == "invalid"


def test_freshness_detects_configuration_and_generator_changes(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    output = tmp_path / "output"
    repository.mkdir()
    _repository(repository)
    _generator(repository, output).generate("repo")
    assert (
        _generator(repository, output, generator_version="next").get_freshness("repo").status
        == "stale_generator"
    )
    assert (
        _generator(repository, output, config_hash="next").get_freshness("repo").status
        == "stale_configuration"
    )


def test_task_bundle_is_bounded_grounded_and_does_not_modify_repository(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    _repository(repository)
    before = {
        path.relative_to(repository): path.read_bytes()
        for path in repository.rglob("*")
        if path.is_file()
    }
    generator = _generator(repository, tmp_path / "output")
    result = generator.create_task_bundle(
        "repo",
        TaskBundleRequest(
            name="service-task",
            objective="Understand repository Service behavior",
            seed_terms=["Service"],
            seed_files=["src/demo/service.py"],
            max_files=3,
            max_symbols=5,
        ),
    )
    content = (tmp_path / "output/repo" / result.relative_output_path).read_text()
    assert "# Task Context Bundle" in content
    assert "Source: src/demo/service.py" in content
    assert len(result.selected_files) <= 3
    after = {
        path.relative_to(repository): path.read_bytes()
        for path in repository.rglob("*")
        if path.is_file()
    }
    assert before == after


def test_bundle_is_added_to_existing_manifest(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    _repository(repository)
    generator = _generator(repository, tmp_path / "output")
    generator.generate("repo")
    generator.create_task_bundle(
        "repo", TaskBundleRequest(name="follow-up", objective="Inspect Service")
    )
    paths = [item.relative_output_path for item in generator.list_artifacts("repo")]
    assert "bundles/follow-up.md" in paths
    assert generator.validate("repo").valid is True
