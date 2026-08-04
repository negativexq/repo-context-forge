from pathlib import Path

import pytest

from repo_context_forge.config import SecurityConfig, WorkspaceConfig
from repo_context_forge.core.code_search import CodeSearchService
from repo_context_forge.core.exceptions import (
    InvalidSearchLimit,
    InvalidSearchPattern,
    InvalidSearchQuery,
    SearchPatternTooLong,
    WorkspaceNotFound,
)
from repo_context_forge.core.repository import RepositoryService
from repo_context_forge.core.workspaces import WorkspaceRegistry
from repo_context_forge.security import RepositoryPathPolicy


def make_search(root: Path, max_size: int = 1_000_000) -> CodeSearchService:
    security = SecurityConfig(max_file_size_bytes=max_size)
    repository = RepositoryService(
        WorkspaceRegistry({"repo": WorkspaceConfig(path=root)}),
        RepositoryPathPolicy(security.denied_patterns, security.max_file_size_bytes),
    )
    return CodeSearchService(repository)


@pytest.fixture
def search_repo(tmp_path: Path) -> CodeSearchService:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text(
        "class Order:\n    pass\nOrder OrderItem models.Order\n"
        "os.getenv('DATABASE_URL')\nos.environ[\"CACHE_URL\"]\n",
        encoding="utf-8",
    )
    (tmp_path / "notes.txt").write_text(
        "order ORDER\n# Order in comment\n'Order in string'\n${TOKEN}\n$PORT env:HOST\n",
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text("DATABASE_URL=secret\n", encoding="utf-8")
    return make_search(tmp_path)


def test_text_search_columns_case_patterns_and_limits(search_repo: CodeSearchService) -> None:
    result = search_repo.search_text("repo", "Order", case_sensitive=True)
    assert [
        (item.relative_path, item.line_number, item.column_start) for item in result.matches
    ] == [
        ("notes.txt", 2, 2),
        ("notes.txt", 3, 1),
        ("src/app.py", 1, 6),
        ("src/app.py", 3, 0),
        ("src/app.py", 3, 6),
        ("src/app.py", 3, 23),
    ]
    insensitive = search_repo.search_text("repo", "order")
    assert any(item.line_number == 1 for item in insensitive.matches)
    assert search_repo.search_text("repo", "order", case_sensitive=True).matches[0].line_number == 1
    included = search_repo.search_text("repo", "Order", include_patterns=["*.py"])
    assert {item.relative_path for item in included.matches} == {"src/app.py"}
    excluded = search_repo.search_text(
        "repo", "Order", include_patterns=["*.py", "*.txt"], exclude_patterns=["src/**"]
    )
    assert {item.relative_path for item in excluded.matches} == {"notes.txt"}
    limited = search_repo.search_text("repo", "Order", max_results=2, max_line_chars=5)
    assert limited.truncated is True
    assert len(limited.matches) == 2
    assert all(len(item.line_text) <= 5 for item in limited.matches)


def test_text_search_validation_and_security(search_repo: CodeSearchService) -> None:
    with pytest.raises(InvalidSearchQuery):
        search_repo.search_text("repo", "  ")
    with pytest.raises(InvalidSearchLimit):
        search_repo.search_text("repo", "x", max_results=0)
    with pytest.raises(WorkspaceNotFound):
        search_repo.search_text("missing", "x")
    assert all(
        item.relative_path != ".env" for item in search_repo.search_text("repo", "secret").matches
    )


def test_regex_search_validation_columns_and_case(search_repo: CodeSearchService) -> None:
    result = search_repo.search_regex("repo", r"Order(?:Item)?")
    assert result.matches[0].match_text == "Order"
    assert all(item.column_end is not None for item in result.matches)
    assert search_repo.search_regex("repo", "ORDER", case_sensitive=True).matches
    assert search_repo.search_regex("repo", "missing").matches == []
    with pytest.raises(InvalidSearchPattern):
        search_repo.search_regex("repo", "[")
    with pytest.raises(SearchPatternTooLong):
        search_repo.search_regex("repo", "x" * 501)


def test_lexical_definitions_references_and_environment(search_repo: CodeSearchService) -> None:
    definitions = search_repo.find_definitions("repo", "Order")
    assert [(item.relative_path, item.line_number) for item in definitions.matches] == [
        ("src/app.py", 1)
    ]
    references = search_repo.find_references("repo", "Order")
    assert any("comment" in item.line_text for item in references.matches)
    assert any("string" in item.line_text for item in references.matches)
    assert not any(
        item.match_text == "Order" and "OrderItem" == item.line_text for item in references.matches
    )
    environment = search_repo.find_environment_variables("repo")
    assert [item.variable_name for item in environment.references] == [
        "TOKEN",
        "PORT",
        "HOST",
        "DATABASE_URL",
        "CACHE_URL",
    ]
    assert all("secret" not in item.line_text for item in environment.references)


def test_config_files_and_unsafe_files_are_skipped(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (tmp_path / "requirements-dev.txt").write_text("pytest\n", encoding="utf-8")
    (tmp_path / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
    (tmp_path / "config" / "settings.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "dataset.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "binary.bin").write_bytes(b"x\x00y")
    (tmp_path / "large.txt").write_text("x" * 100, encoding="utf-8")
    service = make_search(tmp_path, max_size=50)
    assert [item.relative_path for item in service.find_config_files("repo")] == [
        "Dockerfile",
        "config/settings.json",
        "pyproject.toml",
        "requirements-dev.txt",
    ]
    result = service.search_text("repo", "x")
    assert {item.relative_path for item in result.matches}.isdisjoint({"binary.bin", "large.txt"})
