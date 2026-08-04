from pathlib import Path

import pytest

from repo_context_forge.context_engine.writer import ContextPackWriter
from repo_context_forge.core.exceptions import (
    ContextOutputError,
    InvalidContextArtifact,
    InvalidTaskBundle,
)


def test_writer_creates_root_writes_atomically_and_preserves_unrelated(tmp_path: Path) -> None:
    root = tmp_path / "output"
    writer = ContextPackWriter(root)
    directory = writer.workspace_directory("repo", create=True)
    unrelated = directory / "notes.txt"
    unrelated.write_text("keep", encoding="utf-8")
    writer.write_artifact("repo", "project-overview.md", b"first")
    writer.write_artifact("repo", "project-overview.md", b"second")
    assert writer.artifact_bytes("repo", "project-overview.md") == b"second"
    assert unrelated.read_text(encoding="utf-8") == "keep"
    assert not list(directory.glob(".rcf-*"))


@pytest.mark.parametrize("workspace", ["../escape", "/absolute", "name with spaces"])
def test_writer_rejects_unsafe_workspace(tmp_path: Path, workspace: str) -> None:
    with pytest.raises(ContextOutputError):
        ContextPackWriter(tmp_path).workspace_directory(workspace, create=True)


def test_writer_rejects_symlink_escape_and_arbitrary_artifact(tmp_path: Path) -> None:
    root = tmp_path / "output"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "repo").symlink_to(outside, target_is_directory=True)
    writer = ContextPackWriter(root)
    with pytest.raises(ContextOutputError):
        writer.workspace_directory("repo", create=True)
    with pytest.raises(InvalidContextArtifact):
        writer.write_artifact("safe", "../secret", b"x")


def test_bundle_names_and_bounded_reads(tmp_path: Path) -> None:
    writer = ContextPackWriter(tmp_path)
    path = writer.bundle_path("task-1")
    writer.write_artifact("repo", path, b"abcdef")
    content, truncated = writer.read_artifact("repo", path, max_chars=3)
    assert (content, truncated) == ("abc", True)
    with pytest.raises(InvalidTaskBundle):
        writer.bundle_path("../task")
