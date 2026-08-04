"""Typed lexical search results."""

from pydantic import Field

from .repository import ImmutableModel


class SearchMatch(ImmutableModel):
    workspace: str
    relative_path: str
    line_number: int
    column_start: int | None = None
    column_end: int | None = None
    line_text: str
    match_text: str | None = None


class SearchResult(ImmutableModel):
    query: str
    matches: list[SearchMatch] = Field(default_factory=list)
    truncated: bool
    files_scanned: int
    files_matched: int


class EnvironmentVariableReference(ImmutableModel):
    workspace: str
    relative_path: str
    line_number: int
    variable_name: str
    reference_style: str
    line_text: str


class EnvironmentVariableResult(ImmutableModel):
    references: list[EnvironmentVariableReference] = Field(default_factory=list)
    truncated: bool
    files_scanned: int
