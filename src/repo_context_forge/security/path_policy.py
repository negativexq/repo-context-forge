"""Path validation and file-read security policy."""

import fnmatch
import re
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

from repo_context_forge.core.exceptions import (
    BinaryFileNotSupported,
    InvalidRepositoryPath,
    RepositoryAccessDenied,
    RepositoryFileTooLarge,
    RepositoryPathNotFound,
)
from repo_context_forge.models import Workspace

_WINDOWS_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\/]|[\\]{2})")


class RepositoryPathPolicy:
    """Apply containment, deny-pattern, size, and UTF-8 checks to repository paths."""

    def __init__(self, denied_patterns: Sequence[str], max_file_size_bytes: int) -> None:
        self._denied_patterns = tuple(pattern.replace("\\", "/") for pattern in denied_patterns)
        self._max_file_size_bytes = max_file_size_bytes

    def resolve(self, workspace: Workspace, relative_path: str | Path) -> Path:
        """Resolve a repository-relative path and enforce workspace containment."""
        candidate_text = str(relative_path).replace("\\", "/")
        if (
            not candidate_text
            or candidate_text.startswith("/")
            or _WINDOWS_ABSOLUTE.match(candidate_text)
        ):
            raise InvalidRepositoryPath("repository path must be relative")
        relative = PurePosixPath(candidate_text)
        if ".." in relative.parts:
            raise InvalidRepositoryPath("repository path traversal is not allowed")
        normalized = PurePosixPath(*(part for part in relative.parts if part not in ("", ".")))
        if self.is_denied(normalized):
            raise RepositoryAccessDenied("repository path is denied by security policy")
        candidate = (workspace.root / Path(*normalized.parts)).resolve()
        if not self._contained(workspace.root, candidate):
            raise RepositoryAccessDenied("repository path escapes workspace root")
        return candidate

    def validate_readable_file(self, workspace: Workspace, relative_path: str | Path) -> Path:
        """Resolve a path and validate that it is a readable supported text file."""
        path = self.resolve(workspace, relative_path)
        if not path.exists():
            raise RepositoryPathNotFound("repository path does not exist")
        if not path.is_file():
            raise RepositoryAccessDenied("repository path is not a file")
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise RepositoryAccessDenied("repository file metadata is unavailable") from exc
        if size > self._max_file_size_bytes:
            raise RepositoryFileTooLarge("repository file exceeds configured size limit")
        self._validate_utf8(path)
        return path

    def is_denied(self, relative_path: Path | PurePosixPath) -> bool:
        """Match patterns against normalized POSIX paths and path components.

        Patterns without a slash match any component, so ``*.key`` also denies
        ``secrets/private.key``. Patterns containing a slash match the complete
        repository-relative path, with ``**/`` and ``/**`` treated as recursive.
        """
        value = PurePosixPath(str(relative_path).replace("\\", "/"))
        path_text = value.as_posix()
        for pattern in self._denied_patterns:
            if "/" not in pattern:
                if any(fnmatch.fnmatchcase(part, pattern) for part in value.parts):
                    return True
                continue
            if fnmatch.fnmatchcase(path_text, pattern):
                return True
            if pattern.startswith("**/"):
                recursive_pattern = pattern[3:]
                if fnmatch.fnmatchcase(path_text, recursive_pattern):
                    return True
                if recursive_pattern.endswith("/**"):
                    directory = recursive_pattern[:-3].rstrip("/")
                    if path_text == directory or path_text.startswith(f"{directory}/"):
                        return True
            if pattern.endswith("/**") and (
                path_text == pattern[:-3].rstrip("/") or path_text.startswith(pattern[:-2])
            ):
                return True
        return False

    @staticmethod
    def _contained(root: Path, candidate: Path) -> bool:
        return candidate == root or root in candidate.parents

    @staticmethod
    def _validate_utf8(path: Path) -> None:
        try:
            with path.open("rb") as file_handle:
                sample = file_handle.read(8192)
        except OSError as exc:
            raise RepositoryAccessDenied("repository file cannot be read") from exc
        if b"\x00" in sample:
            raise BinaryFileNotSupported("binary repository files are not supported")
        try:
            sample.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise BinaryFileNotSupported("repository file is not valid UTF-8 text") from exc
