"""Deterministic, security-restricted repository operations."""

import fnmatch
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path, PurePosixPath
from typing import Literal

from repo_context_forge.models import (
    FileContent,
    FileInfo,
    RepositoryTree,
    RepositoryTreeEntry,
    Workspace,
)
from repo_context_forge.security.path_policy import RepositoryPathPolicy

from .exceptions import (
    BinaryFileNotSupported,
    InvalidLineRange,
    InvalidRepositoryLimit,
    RepositoryAccessDenied,
    RepositoryFileTooLarge,
    RepositoryPathNotFound,
)
from .workspaces import WorkspaceRegistry


class RepositoryService:
    """Coordinate workspace lookup and all repository filesystem operations."""

    def __init__(
        self,
        registry: WorkspaceRegistry,
        policy: RepositoryPathPolicy,
        default_tree_depth: int = 4,
        max_tree_entries: int = 2_000,
    ) -> None:
        self._registry = registry
        self._policy = policy
        self._default_tree_depth = self._positive_limit(default_tree_depth, "default_tree_depth")
        self._max_tree_entries = self._positive_limit(max_tree_entries, "max_tree_entries")

    def list_workspaces(self) -> list[Workspace]:
        return self._registry.list_workspaces()

    def get_repository_tree(
        self,
        workspace: str,
        max_depth: int | None = None,
        max_entries: int | None = None,
    ) -> RepositoryTree:
        root = self._registry.get_workspace(workspace)
        depth_limit = (
            self._positive_limit(max_depth, "max_depth")
            if max_depth is not None
            else self._default_tree_depth
        )
        entry_limit = (
            self._positive_limit(max_entries, "max_entries")
            if max_entries is not None
            else self._max_tree_entries
        )
        entries: list[RepositoryTreeEntry] = []
        truncated = False

        def walk(directory: Path, parent: PurePosixPath, depth: int) -> None:
            nonlocal truncated
            children = self._ordered_children(directory, root)
            for child in children:
                if len(entries) >= entry_limit:
                    truncated = True
                    return
                relative = parent / child.name
                if self._skip_tree_path(root, relative, child):
                    continue
                kind: Literal["file", "directory"] = "directory" if child.is_dir() else "file"
                size = None if kind == "directory" else self._safe_size(child)
                entries.append(
                    RepositoryTreeEntry(
                        path=relative.as_posix(),
                        name=child.name,
                        kind=kind,
                        depth=depth,
                        size_bytes=size,
                    )
                )
                if kind == "directory" and depth < depth_limit and not child.is_symlink():
                    walk(child, relative, depth + 1)

        walk(root.root, PurePosixPath(), 1)
        return RepositoryTree(workspace=workspace, entries=entries, truncated=truncated)

    def find_files(self, workspace: str, pattern: str, limit: int = 200) -> list[FileInfo]:
        root = self._registry.get_workspace(workspace)
        if limit <= 0:
            raise InvalidRepositoryLimit("file result limit must be positive")
        matches: list[FileInfo] = []
        for path in self._iter_files(root.root, root):
            relative = self._relative(path, root)
            if self._matches_pattern(relative, pattern):
                matches.append(self._file_info(workspace, relative, path))
        return sorted(matches, key=lambda item: item.relative_path)[:limit]

    def iter_repository_files(
        self,
        workspace: str,
        *,
        include_patterns: Sequence[str] | None = None,
        exclude_patterns: Sequence[str] | None = None,
        allowed_suffixes: set[str] | None = None,
    ) -> Iterator[FileInfo]:
        """Yield safe readable files in repository-relative alphabetical order."""
        root = self._registry.get_workspace(workspace)
        candidates: list[FileInfo] = []
        for path in self._iter_files(root.root, root):
            relative = self._relative(path, root)
            if include_patterns and not any(
                self._matches_pattern(relative, pattern) for pattern in include_patterns
            ):
                continue
            if exclude_patterns and any(
                self._matches_pattern(relative, pattern) for pattern in exclude_patterns
            ):
                continue
            if allowed_suffixes is not None and path.suffix not in allowed_suffixes:
                continue
            try:
                self._policy.validate_readable_file(root, relative)
            except (BinaryFileNotSupported, RepositoryFileTooLarge, RepositoryAccessDenied):
                continue
            candidates.append(self._file_info(workspace, relative, path))
        yield from sorted(candidates, key=lambda item: item.relative_path)

    def iter_file_lines(self, workspace: str, relative_path: str) -> Iterator[tuple[int, str]]:
        """Yield UTF-8 text lines after applying all repository read policies."""
        root = self._registry.get_workspace(workspace)
        path = self._policy.validate_readable_file(root, relative_path)
        try:
            with path.open(encoding="utf-8", newline="") as file_handle:
                yield from enumerate(file_handle, start=1)
        except UnicodeDecodeError as exc:
            raise BinaryFileNotSupported("repository file is not valid UTF-8 text") from exc
        except OSError as exc:
            raise RepositoryAccessDenied("repository file cannot be read") from exc

    def read_file(self, workspace: str, relative_path: str, max_chars: int = 30_000) -> FileContent:
        if max_chars <= 0:
            raise InvalidRepositoryLimit("max_chars must be positive")
        root = self._registry.get_workspace(workspace)
        path = self._policy.validate_readable_file(root, relative_path)
        text = self._read_text(path)
        returned = text[:max_chars]
        lines = returned.splitlines(keepends=True)
        if returned and not lines:
            lines = [returned]
        return FileContent(
            workspace=workspace,
            relative_path=self._relative(path, root),
            content=returned,
            start_line=1,
            end_line=len(lines),
            truncated=len(returned) < len(text),
        )

    def read_file_range(
        self,
        workspace: str,
        relative_path: str,
        start_line: int,
        end_line: int,
    ) -> FileContent:
        if start_line < 1 or end_line < start_line:
            raise InvalidLineRange("line range must start at 1 and end at or after start")
        root = self._registry.get_workspace(workspace)
        path = self._policy.validate_readable_file(root, relative_path)
        text = self._read_text(path)
        lines = text.splitlines(keepends=True)
        if not lines:
            if start_line != 1:
                raise InvalidLineRange("line range is outside the empty file")
            return FileContent(
                workspace=workspace,
                relative_path=self._relative(path, root),
                content="",
                start_line=1,
                end_line=0,
                truncated=end_line > 0,
            )
        if start_line > len(lines):
            raise InvalidLineRange("line range starts beyond end of file")
        selected = lines[start_line - 1 : end_line]
        return FileContent(
            workspace=workspace,
            relative_path=self._relative(path, root),
            content="".join(selected),
            start_line=start_line,
            end_line=start_line + len(selected) - 1,
            truncated=end_line > len(lines),
        )

    def get_file_metadata(self, workspace: str, relative_path: str) -> FileInfo:
        root = self._registry.get_workspace(workspace)
        path = self._policy.resolve(root, relative_path)
        if not path.exists():
            raise RepositoryPathNotFound("repository path does not exist")
        if path.is_symlink() and not self._contained(root.root, path.resolve()):
            raise RepositoryAccessDenied("repository path escapes workspace root")
        if not path.is_file() and not path.is_dir():
            raise RepositoryAccessDenied("repository path is not a supported filesystem entry")
        return self._file_info(workspace, self._relative(path, root), path)

    def validate_repository_path(self, workspace: str, relative_path: str) -> str:
        """Validate and normalize a repository path without requiring it to exist."""
        root = self._registry.get_workspace(workspace)
        path = self._policy.resolve(root, relative_path)
        return self._relative(path, root)

    @staticmethod
    def _positive_limit(value: int, name: str) -> int:
        if value <= 0:
            raise InvalidRepositoryLimit(f"{name} must be positive")
        return value

    def _ordered_children(self, directory: Path, root: Workspace) -> list[Path]:
        children: list[Path] = []
        try:
            candidates = list(directory.iterdir())
        except OSError as exc:
            raise RepositoryAccessDenied("repository directory cannot be read") from exc
        for child in candidates:
            relative = self._relative(child, root)
            if self._policy.is_denied(PurePosixPath(relative)):
                continue
            if child.is_symlink():
                try:
                    if not self._contained(root.root, child.resolve()):
                        continue
                except OSError:
                    continue
            children.append(child)
        return sorted(
            children,
            key=lambda path: (not path.is_dir(), path.name.casefold(), path.name),
        )

    def _iter_files(self, directory: Path, root: Workspace) -> Iterable[Path]:
        for child in self._ordered_children(directory, root):
            if child.is_dir() and not child.is_symlink():
                yield from self._iter_files(child, root)
            elif child.is_file():
                yield child

    def _skip_tree_path(self, root: Workspace, relative: PurePosixPath, path: Path) -> bool:
        if self._policy.is_denied(relative):
            return True
        if path.is_symlink():
            try:
                return not self._contained(root.root, path.resolve())
            except OSError:
                return True
        return False

    @staticmethod
    def _contained(root: Path, candidate: Path) -> bool:
        return candidate == root or root in candidate.parents

    @staticmethod
    def _safe_size(path: Path) -> int | None:
        try:
            return path.stat().st_size
        except OSError:
            return None

    @staticmethod
    def _relative(path: Path, root: Workspace) -> str:
        return PurePosixPath(path.relative_to(root.root)).as_posix()

    @staticmethod
    def _matches_pattern(relative: str, pattern: str) -> bool:
        normalized = pattern.replace("\\", "/")
        if "/" not in normalized:
            return any(
                fnmatch.fnmatchcase(part, normalized) for part in PurePosixPath(relative).parts
            )
        recursive_zero_segment = normalized.replace("/**/", "/")
        return (
            fnmatch.fnmatchcase(relative, normalized)
            or PurePosixPath(relative).match(normalized)
            or fnmatch.fnmatchcase(relative, recursive_zero_segment)
        )

    @staticmethod
    def _read_text(path: Path) -> str:
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise RepositoryAccessDenied("repository file cannot be read") from exc
        if b"\x00" in data[:8192]:
            raise BinaryFileNotSupported("binary repository files are not supported")
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise BinaryFileNotSupported("repository file is not valid UTF-8 text") from exc

    @staticmethod
    def _file_info(workspace: str, relative: str, path: Path) -> FileInfo:
        return FileInfo(
            workspace=workspace,
            relative_path=relative,
            name=path.name,
            suffix=path.suffix,
            size_bytes=path.stat().st_size,
            is_directory=path.is_dir(),
        )
