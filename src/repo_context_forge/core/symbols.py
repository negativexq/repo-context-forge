"""Static Python symbol intelligence over secured repository source files."""

import ast
from collections.abc import Iterator, Sequence

from repo_context_forge.models import (
    ModuleImport,
    PythonParseFailure,
    PythonSymbol,
    ReferenceKind,
    SymbolKind,
    SymbolReference,
    SymbolReferenceResult,
    SymbolSearchResult,
    SymbolSource,
)
from repo_context_forge.parsing import ParsedPythonModule, PythonAstParser

from .exceptions import (
    AmbiguousPythonSymbol,
    InvalidRepositoryLimit,
    PythonSourceParseError,
    PythonSymbolNotFound,
    UnsupportedSymbolFile,
)
from .repository import RepositoryService

MAX_REFERENCE_LINE_CHARS = 500


class PythonSymbolService:
    """Provide syntax-level Python intelligence without executing repository code."""

    def __init__(self, repository: RepositoryService, parser: PythonAstParser) -> None:
        self._repository = repository
        self._parser = parser

    def list_symbols(
        self,
        workspace: str,
        *,
        relative_path: str | None = None,
        name_filter: str | None = None,
        kinds: Sequence[SymbolKind] | None = None,
        max_results: int = 500,
    ) -> SymbolSearchResult:
        self._positive(max_results, "symbol result limit")
        symbols: list[PythonSymbol] = []
        failures: list[PythonParseFailure] = []
        files_scanned = 0
        for path in self._python_paths(workspace, relative_path):
            files_scanned += 1
            try:
                parsed = self._parse_file(workspace, path)
            except PythonSourceParseError as exc:
                if relative_path is not None:
                    raise
                failures.append(self._failure(workspace, path, exc))
                continue
            for symbol in parsed.symbols:
                if name_filter is not None and name_filter not in symbol.name:
                    continue
                if kinds is not None and symbol.kind not in kinds:
                    continue
                symbols.append(symbol)
        symbols.sort(key=lambda item: (item.qualified_name, item.location.start_line))
        return SymbolSearchResult(
            symbols=symbols[:max_results],
            truncated=len(symbols) > max_results,
            files_scanned=files_scanned,
            parse_failures=failures,
        )

    def get_symbol(self, workspace: str, qualified_name: str) -> PythonSymbol:
        matches = [
            symbol
            for parsed in self._parsed_modules(workspace)
            for symbol in parsed.symbols
            if symbol.qualified_name == qualified_name
        ]
        if not matches:
            raise PythonSymbolNotFound("Python symbol was not found")
        if len(matches) > 1:
            raise AmbiguousPythonSymbol("qualified Python symbol is ambiguous")
        return matches[0]

    def find_symbol_definitions(
        self, workspace: str, name: str, *, max_results: int = 100
    ) -> SymbolSearchResult:
        self._positive(max_results, "symbol result limit")
        symbols: list[PythonSymbol] = []
        failures: list[PythonParseFailure] = []
        files_scanned = 0
        for path in self._python_paths(workspace, None):
            files_scanned += 1
            try:
                parsed = self._parse_file(workspace, path)
            except PythonSourceParseError as exc:
                failures.append(self._failure(workspace, path, exc))
                continue
            symbols.extend(symbol for symbol in parsed.symbols if symbol.name == name)
        symbols.sort(key=lambda item: (item.qualified_name, item.location.start_line))
        return SymbolSearchResult(
            symbols=symbols[:max_results],
            truncated=len(symbols) > max_results,
            files_scanned=files_scanned,
            parse_failures=failures,
        )

    def find_symbol_references(
        self,
        workspace: str,
        name: str,
        *,
        relative_path: str | None = None,
        max_results: int = 300,
    ) -> SymbolReferenceResult:
        self._positive(max_results, "reference result limit")
        references: list[SymbolReference] = []
        failures: list[PythonParseFailure] = []
        files_scanned = 0
        for path in self._python_paths(workspace, relative_path):
            files_scanned += 1
            try:
                parsed = self._parse_file(workspace, path)
            except PythonSourceParseError as exc:
                if relative_path is not None:
                    raise
                failures.append(self._failure(workspace, path, exc))
                continue
            collector = _ReferenceCollector(workspace, path, name, parsed.source)
            collector.visit(parsed.tree)
            references.extend(collector.references)
        references.sort(
            key=lambda item: (item.relative_path, item.line_number, item.column_start or -1)
        )
        return SymbolReferenceResult(
            references=references[:max_results],
            truncated=len(references) > max_results,
            files_scanned=files_scanned,
            parse_failures=failures,
        )

    def get_module_imports(self, workspace: str, relative_path: str) -> list[ModuleImport]:
        self._require_python(relative_path)
        return self._parse_file(workspace, relative_path).imports

    def get_symbol_source(
        self,
        workspace: str,
        qualified_name: str,
        *,
        max_chars: int = 30_000,
    ) -> SymbolSource:
        self._positive(max_chars, "symbol source character limit")
        symbol = self.get_symbol(workspace, qualified_name)
        content = self._repository.read_file_range(
            workspace,
            symbol.location.relative_path,
            symbol.location.start_line,
            symbol.location.end_line,
        )
        returned = content.content[:max_chars]
        returned_lines = returned.splitlines(keepends=True)
        end_line = (
            symbol.location.start_line + len(returned_lines) - 1
            if returned_lines
            else symbol.location.start_line
        )
        return SymbolSource(
            symbol=symbol,
            content=returned,
            start_line=symbol.location.start_line,
            end_line=end_line,
            truncated=len(returned) < len(content.content),
        )

    def get_callers(
        self, workspace: str, function_name: str, *, max_results: int = 200
    ) -> SymbolReferenceResult:
        result = self.find_symbol_references(workspace, function_name, max_results=max_results * 4)
        calls = [item for item in result.references if item.reference_kind == "call"]
        return SymbolReferenceResult(
            references=calls[:max_results],
            truncated=len(calls) > max_results or result.truncated,
            files_scanned=result.files_scanned,
            parse_failures=result.parse_failures,
        )

    def get_callees(
        self, workspace: str, qualified_name: str, *, max_results: int = 200
    ) -> SymbolReferenceResult:
        self._positive(max_results, "callee result limit")
        symbol = self.get_symbol(workspace, qualified_name)
        if symbol.kind not in {"function", "async_function", "method", "async_method", "property"}:
            raise UnsupportedSymbolFile("selected symbol is not callable")
        parsed = self._parse_file(workspace, symbol.location.relative_path)
        node = parsed.symbol_nodes.get(qualified_name)
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            raise PythonSymbolNotFound("Python function body was not found")
        collector = _CalleeCollector(workspace, symbol.location.relative_path, parsed.source)
        for statement in node.body:
            collector.visit(statement)
        references = sorted(
            collector.references,
            key=lambda item: (item.line_number, item.column_start or -1, item.symbol_name),
        )
        return SymbolReferenceResult(
            references=references[:max_results],
            truncated=len(references) > max_results,
            files_scanned=1,
        )

    def _parsed_modules(self, workspace: str) -> Iterator[ParsedPythonModule]:
        for path in self._python_paths(workspace, None):
            try:
                yield self._parse_file(workspace, path)
            except PythonSourceParseError:
                continue

    def _python_paths(self, workspace: str, relative_path: str | None) -> Iterator[str]:
        if relative_path is not None:
            self._require_python(relative_path)
            self._repository.get_file_metadata(workspace, relative_path)
            yield relative_path
            return
        for file_info in self._repository.iter_repository_files(
            workspace, allowed_suffixes={".py"}
        ):
            yield file_info.relative_path

    def _parse_file(self, workspace: str, relative_path: str) -> ParsedPythonModule:
        source = "".join(
            line for _, line in self._repository.iter_file_lines(workspace, relative_path)
        )
        return self._parser.parse(workspace, relative_path, source)

    @staticmethod
    def _require_python(relative_path: str) -> None:
        if not relative_path.endswith(".py"):
            raise UnsupportedSymbolFile("Python symbol analysis requires a .py file")

    @staticmethod
    def _failure(
        workspace: str, relative_path: str, error: PythonSourceParseError
    ) -> PythonParseFailure:
        return PythonParseFailure(
            workspace=workspace,
            relative_path=relative_path,
            message=str(error),
        )

    @staticmethod
    def _positive(value: int, label: str) -> None:
        if value <= 0:
            raise InvalidRepositoryLimit(f"{label} must be positive")


class _ReferenceCollector(ast.NodeVisitor):
    def __init__(self, workspace: str, relative_path: str, target: str, source: str) -> None:
        self.workspace = workspace
        self.relative_path = relative_path
        self.target = target
        self.lines = source.splitlines()
        self.references: list[SymbolReference] = []
        self._seen: set[tuple[int, int, str]] = set()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if node.name == self.target:
            self._add(node, "definition", node.name)
        for base in node.bases:
            if _final_name(base) == self.target:
                self._add(base, "base_class", self.target)
        for decorator in node.decorator_list:
            if _final_name(decorator) == self.target:
                self._add(decorator, "decorator", self.target)
        for statement in node.body:
            self.visit(statement)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_Call(self, node: ast.Call) -> None:
        if _final_name(node.func) == self.target:
            self._add(node.func, "call", self.target)
        else:
            self.visit(node.func)
        for argument in [*node.args, *(keyword.value for keyword in node.keywords)]:
            self.visit(argument)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr == self.target:
            self._add(node, "attribute", node.attr)
        self.visit(node.value)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id == self.target:
            self._add(node, "name", node.id)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name.rsplit(".", 1)[-1] == self.target or alias.asname == self.target:
                self._add(node, "import", self.target)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            if alias.name == self.target or alias.asname == self.target:
                self._add(node, "import", self.target)

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        if node.name == self.target:
            self._add(node, "definition", node.name)
        annotations = [
            argument.annotation
            for argument in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
            if argument.annotation
        ]
        if node.args.vararg and node.args.vararg.annotation:
            annotations.append(node.args.vararg.annotation)
        if node.args.kwarg and node.args.kwarg.annotation:
            annotations.append(node.args.kwarg.annotation)
        if node.returns is not None:
            annotations.append(node.returns)
        for annotation in annotations:
            if any(_final_name(item) == self.target for item in ast.walk(annotation)):
                self._add(annotation, "annotation", self.target)
        for decorator in node.decorator_list:
            if _final_name(decorator) == self.target:
                self._add(decorator, "decorator", self.target)
        for statement in node.body:
            self.visit(statement)

    def _add(self, node: ast.AST, kind: ReferenceKind, name: str) -> None:
        line_number = getattr(node, "lineno", 1)
        column = getattr(node, "col_offset", 0)
        identity = (line_number, column, kind)
        if identity in self._seen:
            return
        self._seen.add(identity)
        line_text = self.lines[line_number - 1] if line_number <= len(self.lines) else ""
        self.references.append(
            SymbolReference(
                workspace=self.workspace,
                symbol_name=name,
                relative_path=self.relative_path,
                line_number=line_number,
                column_start=column,
                line_text=line_text[:MAX_REFERENCE_LINE_CHARS],
                reference_kind=kind,
            )
        )


class _CalleeCollector(ast.NodeVisitor):
    def __init__(self, workspace: str, relative_path: str, source: str) -> None:
        self.workspace = workspace
        self.relative_path = relative_path
        self.lines = source.splitlines()
        self.references: list[SymbolReference] = []

    def visit_Call(self, node: ast.Call) -> None:
        name = _dotted_name(node.func)
        if name:
            line = self.lines[node.lineno - 1] if node.lineno <= len(self.lines) else ""
            self.references.append(
                SymbolReference(
                    workspace=self.workspace,
                    symbol_name=name,
                    relative_path=self.relative_path,
                    line_number=node.lineno,
                    column_start=node.col_offset,
                    line_text=line[:MAX_REFERENCE_LINE_CHARS],
                    reference_kind="call",
                )
            )
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        return

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        return

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        return


def _final_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _dotted_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _dotted_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return None
