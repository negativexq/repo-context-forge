from pathlib import Path

import pytest

from repo_context_forge.config import SecurityConfig, WorkspaceConfig
from repo_context_forge.core.exceptions import (
    BinaryFileNotSupported,
    InvalidLineRange,
    InvalidRepositoryLimit,
    RepositoryAccessDenied,
    RepositoryFileTooLarge,
    RepositoryPathNotFound,
    WorkspaceNotFound,
)
from repo_context_forge.core.repository import RepositoryService
from repo_context_forge.core.workspaces import WorkspaceRegistry
from repo_context_forge.security.path_policy import RepositoryPathPolicy


def make_service(root: Path, *, max_file_size: int = 1_000_000) -> RepositoryService:
    registry = WorkspaceRegistry({"repo": WorkspaceConfig(path=root)})
    security = SecurityConfig(max_file_size_bytes=max_file_size)
    policy = RepositoryPathPolicy(security.denied_patterns, security.max_file_size_bytes)
    return RepositoryService(
        registry,
        policy,
        default_tree_depth=security.default_tree_depth,
        max_tree_entries=security.max_tree_entries,
    )


@pytest.fixture
def repository(tmp_path: Path) -> tuple[Path, RepositoryService]:
    (tmp_path / "src" / "domain").mkdir(parents=True)
    (tmp_path / "src" / "app.py").write_text("one\ntwo\nthree\n", encoding="utf-8")
    (tmp_path / "src" / "domain" / "models.py").write_text("class Model: pass\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("readme\n", encoding="utf-8")
    (tmp_path / ".env").write_text("not exposed", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "package.js").write_text("not exposed", encoding="utf-8")
    return tmp_path, make_service(tmp_path)


def test_tree_is_deterministic_depth_limited_and_denied(
    repository: tuple[Path, RepositoryService],
) -> None:
    _, service = repository
    tree = service.get_repository_tree("repo", max_depth=2)
    assert [entry.path for entry in tree.entries] == [
        "src",
        "src/domain",
        "src/app.py",
        "README.md",
    ]
    assert all(
        ".env" not in entry.path and "node_modules" not in entry.path for entry in tree.entries
    )
    assert tree.entries[0].depth == 1
    assert tree.entries[2].depth == 2


def test_tree_entry_limit_marks_truncation(repository: tuple[Path, RepositoryService]) -> None:
    _, service = repository
    tree = service.get_repository_tree("repo", max_entries=2)
    assert len(tree.entries) == 2
    assert tree.truncated is True
    with pytest.raises(InvalidRepositoryLimit):
        service.get_repository_tree("repo", max_entries=0)
    with pytest.raises(InvalidRepositoryLimit):
        service.get_repository_tree("repo", max_depth=0)


def test_empty_repository_tree(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    assert service.get_repository_tree("repo").entries == []


def test_tree_does_not_follow_symlink_directory(tmp_path: Path) -> None:
    target = tmp_path.parent / f"{tmp_path.name}-target"
    target.mkdir()
    (target / "secret.py").write_text("secret", encoding="utf-8")
    link = tmp_path / "linked"
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation unavailable")
    tree = make_service(tmp_path).get_repository_tree("repo")
    assert "linked/secret.py" not in {entry.path for entry in tree.entries}


def test_find_patterns_limits_and_denials(repository: tuple[Path, RepositoryService]) -> None:
    _, service = repository
    assert [item.relative_path for item in service.find_files("repo", "*.py")] == [
        "src/app.py",
        "src/domain/models.py",
    ]
    assert [item.relative_path for item in service.find_files("repo", "**/*.py")] == [
        "src/app.py",
        "src/domain/models.py",
    ]
    assert [item.relative_path for item in service.find_files("repo", "src/**/*.py")] == [
        "src/app.py",
        "src/domain/models.py",
    ]
    assert service.find_files("repo", "*.toml") == []
    assert len(service.find_files("repo", "*.py", limit=1)) == 1
    with pytest.raises(InvalidRepositoryLimit):
        service.find_files("repo", "*.py", limit=0)


def test_find_is_recursive_case_sensitive_includes_hidden_and_ignores_gitignore(
    tmp_path: Path,
) -> None:
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / ".hidden.py").write_text("hidden\n", encoding="utf-8")
    (tmp_path / "nested" / "ignored.py").write_text("ignored\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("nested/ignored.py\n", encoding="utf-8")
    service = make_service(tmp_path)

    assert [item.relative_path for item in service.find_files("repo", "*.py")] == [
        "nested/.hidden.py",
        "nested/ignored.py",
    ]
    assert service.find_files("repo", "*.PY") == []


def test_reading_and_ranges(repository: tuple[Path, RepositoryService]) -> None:
    _, service = repository
    complete = service.read_file("repo", "src/app.py")
    assert complete.content == "one\ntwo\nthree\n"
    assert (complete.start_line, complete.end_line, complete.truncated) == (1, 3, False)
    truncated = service.read_file("repo", "src/app.py", max_chars=4)
    assert truncated.content == "one\n"
    assert (truncated.end_line, truncated.truncated) == (1, True)
    selected = service.read_file_range("repo", "src/app.py", 2, 9)
    assert selected.content == "two\nthree\n"
    assert (selected.start_line, selected.end_line, selected.truncated) == (2, 3, True)
    with pytest.raises(InvalidLineRange):
        service.read_file_range("repo", "src/app.py", 0, 1)
    with pytest.raises(InvalidLineRange):
        service.read_file_range("repo", "src/app.py", 3, 2)
    with pytest.raises(InvalidLineRange):
        service.read_file_range("repo", "src/app.py", 4, 4)


def test_empty_range_and_metadata(
    repository: tuple[Path, RepositoryService], tmp_path: Path
) -> None:
    _, service = repository
    empty = tmp_path / "empty.txt"
    empty.touch()
    content = service.read_file_range("repo", "empty.txt", 1, 2)
    assert (content.content, content.start_line, content.end_line, content.truncated) == (
        "",
        1,
        0,
        True,
    )
    info = service.get_file_metadata("repo", "src/app.py")
    assert (info.name, info.suffix, info.is_directory) == ("app.py", ".py", False)
    directory_info = service.get_file_metadata("repo", "src")
    assert directory_info.is_directory is True


def test_explicit_failures_are_not_silently_empty(
    repository: tuple[Path, RepositoryService],
) -> None:
    _, service = repository
    with pytest.raises(WorkspaceNotFound):
        service.get_repository_tree("missing")
    with pytest.raises(RepositoryAccessDenied):
        service.read_file("repo", ".env")
    with pytest.raises(RepositoryPathNotFound):
        service.get_file_metadata("repo", "missing.txt")
    with pytest.raises(RepositoryAccessDenied):
        service.read_file("repo", "src")


def test_binary_and_oversized_files_are_rejected(tmp_path: Path) -> None:
    (tmp_path / "binary").write_bytes(b"\x00binary")
    (tmp_path / "large").write_text("12345", encoding="utf-8")
    service = make_service(tmp_path)
    with pytest.raises(BinaryFileNotSupported):
        service.read_file("repo", "binary")
    limited_service = make_service(tmp_path, max_file_size=4)
    with pytest.raises(RepositoryFileTooLarge):
        limited_service.read_file("repo", "large")
