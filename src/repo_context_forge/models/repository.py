"""Typed models returned by repository services."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict


class ImmutableModel(BaseModel):
    """Base model for immutable service results."""

    model_config = ConfigDict(frozen=True)


class Workspace(ImmutableModel):
    """A named, resolved repository root."""

    name: str
    root: Path


class FileInfo(ImmutableModel):
    """Safe metadata for a repository file or directory."""

    workspace: str
    relative_path: str
    name: str
    suffix: str
    size_bytes: int
    is_directory: bool


class FileContent(ImmutableModel):
    """Text returned from a repository file read."""

    workspace: str
    relative_path: str
    content: str
    start_line: int
    end_line: int
    truncated: bool


class RepositoryTreeEntry(ImmutableModel):
    """One bounded entry in a repository tree."""

    path: str
    name: str
    kind: Literal["file", "directory"]
    depth: int
    size_bytes: int | None


class RepositoryTree(ImmutableModel):
    """A deterministic, bounded repository tree."""

    workspace: str
    entries: list[RepositoryTreeEntry]
    truncated: bool
