from pathlib import Path

import pytest

from repo_context_forge.config import SecurityConfig
from repo_context_forge.core.exceptions import (
    BinaryFileNotSupported,
    InvalidRepositoryPath,
    RepositoryAccessDenied,
    RepositoryFileTooLarge,
)
from repo_context_forge.models import Workspace
from repo_context_forge.security.path_policy import RepositoryPathPolicy


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    return Workspace(name="test", root=tmp_path)


@pytest.fixture
def policy() -> RepositoryPathPolicy:
    config = SecurityConfig()
    return RepositoryPathPolicy(config.denied_patterns, config.max_file_size_bytes)


def test_valid_nested_path_and_absolute_paths_are_handled(
    workspace: Workspace, policy: RepositoryPathPolicy
) -> None:
    nested = workspace.root / "src"
    nested.mkdir()
    file_path = nested / "app.py"
    file_path.write_text("print('ok')", encoding="utf-8")
    assert policy.resolve(workspace, "src/app.py") == file_path.resolve()
    with pytest.raises(InvalidRepositoryPath):
        policy.resolve(workspace, "/etc/passwd")
    with pytest.raises(InvalidRepositoryPath):
        policy.resolve(workspace, r"C:\Windows\system.ini")


@pytest.mark.parametrize("relative", ["../secret.txt", "src/../../secret.txt"])
def test_traversal_is_rejected(
    workspace: Workspace, policy: RepositoryPathPolicy, relative: str
) -> None:
    with pytest.raises(InvalidRepositoryPath):
        policy.resolve(workspace, relative)


@pytest.mark.parametrize(
    "relative",
    [
        ".env",
        ".env.local",
        "secrets/private.pem",
        ".git/config",
        "node_modules/pkg.js",
        "src/.venv/x",
    ],
)
def test_denied_patterns_apply_at_root_and_nested_levels(
    workspace: Workspace, policy: RepositoryPathPolicy, relative: str
) -> None:
    with pytest.raises(RepositoryAccessDenied):
        policy.resolve(workspace, relative)


def test_files_are_utf8_only_and_size_limited(
    workspace: Workspace, policy: RepositoryPathPolicy
) -> None:
    text_file = workspace.root / "text.txt"
    text_file.write_text("hello", encoding="utf-8")
    assert policy.validate_readable_file(workspace, "text.txt") == text_file.resolve()
    bom_file = workspace.root / "bom.txt"
    bom_file.write_bytes(b"\xef\xbb\xbfhello")
    assert policy.validate_readable_file(workspace, "bom.txt") == bom_file.resolve()
    binary = workspace.root / "binary.bin"
    binary.write_bytes(b"abc\x00def")
    with pytest.raises(BinaryFileNotSupported):
        policy.validate_readable_file(workspace, "binary.bin")
    invalid = workspace.root / "invalid.bin"
    invalid.write_bytes(b"\xff\xfe")
    with pytest.raises(BinaryFileNotSupported):
        policy.validate_readable_file(workspace, "invalid.bin")
    small_policy = RepositoryPathPolicy([], 2)
    with pytest.raises(RepositoryFileTooLarge):
        small_policy.validate_readable_file(workspace, "text.txt")


def test_directories_are_not_readable_files(
    workspace: Workspace, policy: RepositoryPathPolicy
) -> None:
    (workspace.root / "directory").mkdir()
    with pytest.raises(RepositoryAccessDenied):
        policy.validate_readable_file(workspace, "directory")


def test_symlink_containment(
    workspace: Workspace, policy: RepositoryPathPolicy, tmp_path: Path
) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    link = workspace.root / "external.txt"
    try:
        link.symlink_to(outside / "secret.txt")
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation unavailable")
    with pytest.raises(RepositoryAccessDenied):
        policy.validate_readable_file(workspace, "external.txt")
