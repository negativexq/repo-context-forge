"""Safe atomic storage boundary for generated context artifacts."""

import os
import re
import tempfile
from pathlib import Path, PurePosixPath

from repo_context_forge.core.exceptions import (
    ContextOutputError,
    ContextPackNotFound,
    InvalidContextArtifact,
    InvalidTaskBundle,
)

OWNED_ARTIFACTS = {
    "manifest.json",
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
_WORKSPACE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_BUNDLE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")


class ContextPackWriter:
    """Write and read only allowlisted artifacts beneath one configured root."""

    def __init__(self, output_root: Path) -> None:
        expanded = output_root.expanduser()
        try:
            expanded.mkdir(parents=True, exist_ok=True)
            self._root = expanded.resolve(strict=True)
        except OSError as exc:
            raise ContextOutputError("context output root cannot be created or resolved") from exc
        if not self._root.is_dir():
            raise ContextOutputError("context output root is not a directory")

    def workspace_directory(self, workspace: str, *, create: bool = False) -> Path:
        self._validate_workspace(workspace)
        candidate = self._root / workspace
        if candidate.is_symlink():
            raise ContextOutputError("context workspace directory must not be a symlink")
        if create:
            try:
                candidate.mkdir(parents=False, exist_ok=True)
                (candidate / "bundles").mkdir(exist_ok=True)
            except OSError as exc:
                raise ContextOutputError("context workspace directory cannot be created") from exc
        self._ensure_contained(candidate)
        return candidate

    def logical_directory(self, workspace: str) -> str:
        self._validate_workspace(workspace)
        return f"{self._root.name}/{workspace}"

    def begin_generation(self, workspace: str) -> Path:
        directory = self.workspace_directory(workspace, create=True)
        manifest = directory / "manifest.json"
        if manifest.exists():
            try:
                manifest.unlink()
            except OSError as exc:
                raise ContextOutputError("existing context manifest cannot be invalidated") from exc
        return directory

    def write_artifact(self, workspace: str, relative_path: str, content: bytes) -> None:
        target = self._artifact_path(workspace, relative_path, create=True)
        try:
            with tempfile.NamedTemporaryFile(
                dir=target.parent, prefix=".rcf-", delete=False
            ) as tmp:
                temporary = Path(tmp.name)
                tmp.write(content)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(temporary, target)
        except OSError as exc:
            if "temporary" in locals():
                temporary.unlink(missing_ok=True)
            raise ContextOutputError("context artifact cannot be written atomically") from exc

    def read_artifact(
        self, workspace: str, relative_path: str, *, max_chars: int = 100_000
    ) -> tuple[str, bool]:
        if max_chars <= 0:
            raise InvalidContextArtifact("artifact read limit must be positive")
        target = self._artifact_path(workspace, relative_path, create=False)
        if not target.is_file() or target.is_symlink():
            raise ContextPackNotFound("context artifact was not found")
        try:
            content = target.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ContextOutputError("context artifact cannot be read") from exc
        return content[:max_chars], len(content) > max_chars

    def artifact_bytes(self, workspace: str, relative_path: str) -> bytes:
        target = self._artifact_path(workspace, relative_path, create=False)
        if not target.is_file() or target.is_symlink():
            raise ContextPackNotFound("context artifact was not found")
        try:
            return target.read_bytes()
        except OSError as exc:
            raise ContextOutputError("context artifact cannot be read") from exc

    @staticmethod
    def bundle_path(name: str) -> str:
        if not _BUNDLE_NAME.fullmatch(name):
            raise InvalidTaskBundle("bundle name must contain only letters, numbers, _ or -")
        return f"bundles/{name}.md"

    def _artifact_path(self, workspace: str, relative_path: str, *, create: bool) -> Path:
        allowed = relative_path in OWNED_ARTIFACTS
        if relative_path.startswith("bundles/"):
            name = PurePosixPath(relative_path).name.removesuffix(".md")
            allowed = relative_path == self.bundle_path(name)
        if not allowed:
            raise InvalidContextArtifact("context artifact name is not allowed")
        directory = self.workspace_directory(workspace, create=create)
        target = directory.joinpath(*PurePosixPath(relative_path).parts)
        if target.is_symlink():
            raise ContextOutputError("context artifact must not be a symlink")
        self._ensure_contained(target)
        return target

    def _ensure_contained(self, path: Path) -> None:
        resolved = path.resolve(strict=False)
        if resolved != self._root and self._root not in resolved.parents:
            raise ContextOutputError("context output path escapes configured root")

    @staticmethod
    def _validate_workspace(workspace: str) -> None:
        if not _WORKSPACE_NAME.fullmatch(workspace):
            raise ContextOutputError("workspace name is unsafe for context output")
