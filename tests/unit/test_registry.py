from pathlib import Path

import pytest

from repo_context_forge.config import WorkspaceConfig
from repo_context_forge.core.exceptions import (
    InvalidWorkspaceName,
    InvalidWorkspaceRoot,
    WorkspaceAlreadyExists,
    WorkspaceNotFound,
)
from repo_context_forge.core.workspaces import WorkspaceRegistry


def test_registry_expands_user_and_lists_deterministically(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / "repo"
    root.mkdir()
    registry = WorkspaceRegistry(
        {
            "zeta": WorkspaceConfig(path=Path("~/repo")),
            "alpha": WorkspaceConfig(path=root),
        }
    )
    assert [item.name for item in registry.list_workspaces()] == ["alpha", "zeta"]
    assert registry.get_workspace("zeta").root == root.resolve()


def test_empty_workspace_map_is_supported() -> None:
    assert WorkspaceRegistry({}).list_workspaces() == []


def test_runtime_registration_and_removal_never_deletes_root(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    marker = root / "marker.txt"
    marker.write_text("safe", encoding="utf-8")
    registry = WorkspaceRegistry({})
    workspace = registry.register_workspace("runtime.repo", root)
    assert workspace.root == root.resolve()
    registry.remove_workspace("runtime.repo")
    assert marker.read_text(encoding="utf-8") == "safe"


@pytest.mark.parametrize("name", ["", "../project", "/absolute", "name with spaces"])
def test_invalid_workspace_names_are_rejected(name: str, tmp_path: Path) -> None:
    with pytest.raises(InvalidWorkspaceName):
        WorkspaceRegistry({name: WorkspaceConfig(path=tmp_path)})


def test_duplicate_registration_and_unknown_removal(tmp_path: Path) -> None:
    registry = WorkspaceRegistry({})
    registry.register_workspace("repo", tmp_path)
    with pytest.raises(WorkspaceAlreadyExists):
        registry.register_workspace("repo", tmp_path)
    with pytest.raises(WorkspaceNotFound):
        registry.remove_workspace("missing")


def test_missing_or_file_root_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(InvalidWorkspaceRoot):
        WorkspaceRegistry({"missing": WorkspaceConfig(path=tmp_path / "missing")})
    file_path = tmp_path / "file"
    file_path.write_text("not a root", encoding="utf-8")
    with pytest.raises(InvalidWorkspaceRoot):
        WorkspaceRegistry({"file": WorkspaceConfig(path=file_path)})
