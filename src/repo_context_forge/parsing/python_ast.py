"""Static Python AST extraction without importing or executing analyzed code."""

import ast
from dataclasses import dataclass
from pathlib import PurePosixPath

from repo_context_forge.core.exceptions import PythonSourceParseError
from repo_context_forge.models import ModuleImport, PythonSymbol, SourceLocation, SymbolKind

MAX_SIGNATURE_CHARS = 500
MAX_DOCSTRING_CHARS = 2_000


@dataclass(slots=True)
class ParsedPythonModule:
    workspace: str
    relative_path: str
    module_name: str
    tree: ast.Module
    source: str
    symbols: list[PythonSymbol]
    imports: list[ModuleImport]
    symbol_nodes: dict[str, ast.AST]


class PythonAstParser:
    """Extract symbols and imports from supplied Python source text."""

    def parse(self, workspace: str, relative_path: str, source: str) -> ParsedPythonModule:
        try:
            tree = ast.parse(source, filename=relative_path, type_comments=True)
        except SyntaxError as exc:
            line = f" at line {exc.lineno}" if exc.lineno is not None else ""
            raise PythonSourceParseError(f"Python source cannot be parsed{line}") from exc
        module_name = self.module_name(relative_path)
        explicit_exports = self._literal_all(tree)
        symbols: list[PythonSymbol] = []
        nodes: dict[str, ast.AST] = {}
        self._extract_body(
            tree.body,
            workspace,
            relative_path,
            module_name,
            [],
            [],
            explicit_exports,
            symbols,
            nodes,
        )
        imports = self._extract_imports(workspace, relative_path, tree)
        return ParsedPythonModule(
            workspace=workspace,
            relative_path=relative_path,
            module_name=module_name,
            tree=tree,
            source=source,
            symbols=sorted(
                symbols, key=lambda symbol: (symbol.location.start_line, symbol.qualified_name)
            ),
            imports=imports,
            symbol_nodes=nodes,
        )

    @staticmethod
    def module_name(relative_path: str) -> str:
        path = PurePosixPath(relative_path)
        parts = list(path.with_suffix("").parts)
        if parts and parts[0] in {"src", "lib"}:
            parts = parts[1:]
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        return ".".join(parts) or "__root__"

    def _extract_body(
        self,
        body: list[ast.stmt],
        workspace: str,
        relative_path: str,
        module_name: str,
        scope_names: list[str],
        scope_kinds: list[str],
        explicit_exports: set[str] | None,
        symbols: list[PythonSymbol],
        nodes: dict[str, ast.AST],
    ) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                self._add_definition(
                    node,
                    "class",
                    workspace,
                    relative_path,
                    module_name,
                    scope_names,
                    explicit_exports,
                    symbols,
                    nodes,
                )
                self._extract_body(
                    node.body,
                    workspace,
                    relative_path,
                    module_name,
                    [*scope_names, node.name],
                    [*scope_kinds, "class"],
                    explicit_exports,
                    symbols,
                    nodes,
                )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = self._function_kind(node, scope_kinds)
                self._add_definition(
                    node,
                    kind,
                    workspace,
                    relative_path,
                    module_name,
                    scope_names,
                    explicit_exports,
                    symbols,
                    nodes,
                )
                self._extract_body(
                    node.body,
                    workspace,
                    relative_path,
                    module_name,
                    [*scope_names, node.name],
                    [*scope_kinds, "function"],
                    explicit_exports,
                    symbols,
                    nodes,
                )
            elif not scope_names and isinstance(node, (ast.Assign, ast.AnnAssign)):
                for name in self._assignment_names(node):
                    assignment_kind: SymbolKind = "constant" if name.isupper() else "variable"
                    qualified = f"{module_name}.{name}"
                    symbol = PythonSymbol(
                        workspace=workspace,
                        qualified_name=qualified,
                        name=name,
                        kind=assignment_kind,
                        location=self._location(relative_path, node),
                        is_exported=self._is_exported(name, explicit_exports),
                    )
                    symbols.append(symbol)
                    nodes[qualified] = node
            else:
                nested = self._nested_statements(node)
                if nested:
                    self._extract_body(
                        nested,
                        workspace,
                        relative_path,
                        module_name,
                        scope_names,
                        scope_kinds,
                        explicit_exports,
                        symbols,
                        nodes,
                    )

    def _add_definition(
        self,
        node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
        kind: SymbolKind,
        workspace: str,
        relative_path: str,
        module_name: str,
        scope_names: list[str],
        explicit_exports: set[str] | None,
        symbols: list[PythonSymbol],
        nodes: dict[str, ast.AST],
    ) -> None:
        qualified = ".".join([module_name, *scope_names, node.name])
        parent = ".".join([module_name, *scope_names]) if scope_names else module_name
        decorators = [self._safe_unparse(item) for item in node.decorator_list]
        top_level = not scope_names
        signature = (
            self._signature(node)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            else None
        )
        docstring = ast.get_docstring(node, clean=False)
        symbol = PythonSymbol(
            workspace=workspace,
            qualified_name=qualified,
            name=node.name,
            kind=kind,
            location=self._location(relative_path, node),
            signature=signature,
            docstring=docstring[:MAX_DOCSTRING_CHARS] if docstring else None,
            parent=parent,
            decorators=decorators,
            is_exported=top_level and self._is_exported(node.name, explicit_exports),
        )
        symbols.append(symbol)
        nodes[qualified] = node

    def _function_kind(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef, scope_kinds: list[str]
    ) -> SymbolKind:
        immediate_class = bool(scope_kinds and scope_kinds[-1] == "class")
        if immediate_class and self._is_property(node):
            return "property"
        if isinstance(node, ast.AsyncFunctionDef):
            return "async_method" if immediate_class else "async_function"
        return "method" if immediate_class else "function"

    @staticmethod
    def _is_property(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
        for decorator in node.decorator_list:
            if isinstance(decorator, ast.Name) and decorator.id == "property":
                return True
            if isinstance(decorator, ast.Attribute) and decorator.attr == "property":
                return True
        return False

    def _signature(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
        try:
            arguments = ast.unparse(node.args)
            returns = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
            value = f"{node.name}({arguments}){returns}"
        except (TypeError, ValueError):
            value = f"{node.name}(...)"
        return " ".join(value.split())[:MAX_SIGNATURE_CHARS]

    @staticmethod
    def _location(relative_path: str, node: ast.stmt) -> SourceLocation:
        return SourceLocation(
            relative_path=relative_path,
            start_line=node.lineno,
            end_line=node.end_lineno or node.lineno,
            start_column=node.col_offset,
            end_column=node.end_col_offset,
        )

    @staticmethod
    def _assignment_names(node: ast.Assign | ast.AnnAssign) -> list[str]:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        return [target.id for target in targets if isinstance(target, ast.Name)]

    @staticmethod
    def _literal_all(tree: ast.Module) -> set[str] | None:
        for node in tree.body:
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if not any(
                isinstance(target, ast.Name) and target.id == "__all__" for target in targets
            ):
                continue
            value = node.value
            if isinstance(value, (ast.List, ast.Tuple)) and all(
                isinstance(item, ast.Constant) and isinstance(item.value, str)
                for item in value.elts
            ):
                exports: set[str] = set()
                for item in value.elts:
                    if isinstance(item, ast.Constant) and isinstance(item.value, str):
                        exports.add(item.value)
                return exports
            return None
        return None

    @staticmethod
    def _is_exported(name: str, explicit_exports: set[str] | None) -> bool:
        return (
            name in explicit_exports if explicit_exports is not None else not name.startswith("_")
        )

    def _extract_imports(
        self, workspace: str, relative_path: str, tree: ast.Module
    ) -> list[ModuleImport]:
        imports: list[ModuleImport] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(
                        ModuleImport(
                            workspace=workspace,
                            relative_path=relative_path,
                            module=alias.name,
                            alias=alias.asname,
                            line_number=node.lineno,
                        )
                    )
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    imports.append(
                        ModuleImport(
                            workspace=workspace,
                            relative_path=relative_path,
                            module=node.module or "",
                            imported_names=[alias.name],
                            alias=alias.asname,
                            level=node.level,
                            line_number=node.lineno,
                        )
                    )
        return sorted(
            imports, key=lambda item: (item.line_number, item.module, item.imported_names)
        )

    @classmethod
    def _nested_statements(cls, node: ast.AST) -> list[ast.stmt]:
        statements: list[ast.stmt] = []
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.stmt):
                statements.append(child)
            elif not isinstance(child, ast.expr):
                statements.extend(cls._nested_statements(child))
        return statements

    @staticmethod
    def _safe_unparse(node: ast.AST) -> str:
        try:
            return ast.unparse(node)[:MAX_SIGNATURE_CHARS]
        except (TypeError, ValueError):
            return "<unavailable>"
