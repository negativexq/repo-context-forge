"""Typed results for read-only local Git intelligence."""

from datetime import datetime
from typing import Literal

from pydantic import Field

from .repository import ImmutableModel
from .symbols import PythonSymbol

GitFileStatusCode = Literal[
    "modified",
    "added",
    "deleted",
    "renamed",
    "copied",
    "untracked",
    "ignored",
    "conflicted",
    "unknown",
]


class GitRepositoryState(ImmutableModel):
    workspace: str
    is_git_repository: bool
    branch: str | None
    head_commit: str | None
    is_dirty: bool
    detached_head: bool


class GitFileStatus(ImmutableModel):
    relative_path: str
    status: GitFileStatusCode
    staged: bool
    original_path: str | None = None


class GitStatusResult(ImmutableModel):
    state: GitRepositoryState
    files: list[GitFileStatus] = Field(default_factory=list)


class GitCommit(ImmutableModel):
    commit_hash: str
    short_hash: str
    author_name: str
    authored_at: datetime
    subject: str
    parent_hashes: list[str] = Field(default_factory=list)


class GitCommitList(ImmutableModel):
    workspace: str
    commits: list[GitCommit] = Field(default_factory=list)
    truncated: bool


class GitChangedFile(ImmutableModel):
    relative_path: str
    change_type: GitFileStatusCode
    additions: int | None = None
    deletions: int | None = None
    original_path: str | None = None


class GitRevisionComparison(ImmutableModel):
    workspace: str
    base_revision: str
    target_revision: str
    merge_base: str | None = None
    files: list[GitChangedFile] = Field(default_factory=list)
    truncated: bool


class GitFileHistoryEntry(ImmutableModel):
    commit: GitCommit
    relative_path: str
    previous_path: str | None = None


class ChangedPythonSymbol(ImmutableModel):
    symbol: PythonSymbol
    changed_start_line: int
    changed_end_line: int
