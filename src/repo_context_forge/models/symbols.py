"""Typed Python syntax intelligence results."""

from typing import Literal

from pydantic import Field

from .repository import ImmutableModel

type SymbolKind = Literal[
    "class",
    "function",
    "async_function",
    "method",
    "async_method",
    "property",
    "constant",
    "variable",
]

type ReferenceKind = Literal[
    "definition",
    "import",
    "call",
    "attribute",
    "name",
    "annotation",
    "base_class",
    "decorator",
]


class SourceLocation(ImmutableModel):
    relative_path: str
    start_line: int
    end_line: int
    start_column: int | None = None
    end_column: int | None = None


class PythonSymbol(ImmutableModel):
    workspace: str
    qualified_name: str
    name: str
    kind: SymbolKind
    location: SourceLocation
    signature: str | None = None
    docstring: str | None = None
    parent: str | None = None
    decorators: list[str] = Field(default_factory=list)
    is_exported: bool = False


class PythonParseFailure(ImmutableModel):
    workspace: str
    relative_path: str
    line_number: int | None = None
    message: str


class SymbolSearchResult(ImmutableModel):
    symbols: list[PythonSymbol] = Field(default_factory=list)
    truncated: bool
    files_scanned: int
    parse_failures: list[PythonParseFailure] = Field(default_factory=list)


class SymbolReference(ImmutableModel):
    workspace: str
    symbol_name: str
    relative_path: str
    line_number: int
    column_start: int | None = None
    line_text: str
    reference_kind: ReferenceKind


class SymbolReferenceResult(ImmutableModel):
    references: list[SymbolReference] = Field(default_factory=list)
    truncated: bool
    files_scanned: int
    parse_failures: list[PythonParseFailure] = Field(default_factory=list)


class ModuleImport(ImmutableModel):
    workspace: str
    relative_path: str
    module: str
    imported_names: list[str] = Field(default_factory=list)
    alias: str | None = None
    level: int = 0
    line_number: int


class SymbolSource(ImmutableModel):
    symbol: PythonSymbol
    content: str
    start_line: int
    end_line: int
    truncated: bool
