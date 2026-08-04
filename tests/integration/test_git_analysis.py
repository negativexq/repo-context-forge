"""Read-only Git service integration tests using temporary repositories."""

import subprocess
from pathlib import Path

import pytest

from repo_context_forge.config import Settings, WorkspaceConfig
from repo_context_forge.core.exceptions import InvalidGitRevision, NotAGitRepository
from repo_context_forge.core.factories import create_git_analysis_service


def _git(root: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", *arguments],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _repository(root: Path) -> None:
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.name", "Fixture User")
    _git(root, "config", "user.email", "fixture@example.invalid")


def _service(root: Path):  # type: ignore[no-untyped-def]
    return create_git_analysis_service(Settings(workspaces={"repo": WorkspaceConfig(path=root)}))


def test_state_status_history_compare_and_changed_files(tmp_path: Path) -> None:
    _repository(tmp_path)
    source = tmp_path / "app.py"
    source.write_text("def first():\n    return 1\n", encoding="utf-8")
    _git(tmp_path, "add", "app.py")
    _git(tmp_path, "commit", "-m", "initial")
    first = _git(tmp_path, "rev-parse", "HEAD")
    source.write_text("def first():\n    return 2\n", encoding="utf-8")
    (tmp_path / "new file.txt").write_text("new\n", encoding="utf-8")
    _git(tmp_path, "add", "app.py")
    _git(tmp_path, "commit", "-m", "update")
    second = _git(tmp_path, "rev-parse", "HEAD")
    (tmp_path / "untracked.txt").write_text("work\n", encoding="utf-8")

    service = _service(tmp_path)
    state = service.get_repository_state("repo")
    assert state.branch == "main"
    assert state.is_dirty is True
    assert service.get_status("repo").files[0].status == "untracked"
    commits = service.get_recent_commits("repo", limit=1)
    assert commits.commits[0].subject == "update"
    assert commits.commits[0].authored_at.tzinfo is not None
    assert commits.truncated is True
    changed = service.get_changed_files("repo", revision=second)[0]
    assert changed.relative_path == "app.py"
    assert (changed.additions, changed.deletions) == (1, 1)
    comparison = service.compare_revisions("repo", first, second)
    assert [item.relative_path for item in comparison.files] == ["app.py"]
    assert (comparison.files[0].additions, comparison.files[0].deletions) == (1, 1)
    assert service.get_file_history("repo", "app.py")[0].commit.subject == "update"
    source.unlink()
    _git(tmp_path, "add", "app.py")
    _git(tmp_path, "commit", "-m", "delete app")
    assert service.get_file_history("repo", "app.py")[0].commit.subject == "delete app"


def test_changed_symbols_use_target_hunk_overlap(tmp_path: Path) -> None:
    _repository(tmp_path)
    source = tmp_path / "module.py"
    source.write_text(
        "def changed():\n    return 1\n\n\ndef untouched():\n    return 2\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", "module.py")
    _git(tmp_path, "commit", "-m", "initial")
    base = _git(tmp_path, "rev-parse", "HEAD")
    source.write_text(
        "def changed():\n    return 10\n\n\ndef untouched():\n    return 2\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", "module.py")
    _git(tmp_path, "commit", "-m", "change function")
    symbols = _service(tmp_path).get_recently_changed_symbols(
        "repo", base_revision=base, target_revision="HEAD"
    )
    assert [symbol.qualified_name for symbol in symbols] == ["module.changed"]


def test_non_git_nested_parent_and_invalid_revision_are_rejected(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    assert _service(plain).get_repository_state("repo").is_git_repository is False
    with pytest.raises(NotAGitRepository):
        _service(plain).get_status("repo")

    parent = tmp_path / "parent"
    parent.mkdir()
    _repository(parent)
    nested = parent / "nested"
    nested.mkdir()
    nested_service = _service(nested)
    assert nested_service.get_repository_state("repo").is_git_repository is False

    (parent / "tracked.txt").write_text("x\n", encoding="utf-8")
    _git(parent, "add", "tracked.txt")
    _git(parent, "commit", "-m", "initial")
    service = _service(parent)
    with pytest.raises(InvalidGitRevision):
        service.compare_revisions("repo", "--help", "HEAD")
    with pytest.raises(InvalidGitRevision):
        service.compare_revisions("repo", "missing-revision", "HEAD")
