"""Tests for deterministic Python AST extraction."""

from repo_context_forge.parsing import PythonAstParser

SOURCE = '''\
__all__ = ["Public", "run"]
CONSTANT = 1
value: int = 2

class Public(Base):
    """Class docs."""
    class Nested:
        pass

    @property
    def name(self) -> str:
        return "name"

    async def execute(self, item: str = "x") -> None:
        async def nested_call() -> None:
            pass

def run(a: int, /, b: str = "x", *args: object, flag: bool = False, **kwargs: object) -> str:
    """Run docs."""
    def inner() -> None:
        pass
    return b

async def _private() -> None:
    pass

import os as operating_system
from .helpers import first, second as other
'''


def test_extracts_symbols_qualified_names_signatures_and_exports() -> None:
    parsed = PythonAstParser().parse("repo", "src/package/module.py", SOURCE)
    by_name = {symbol.qualified_name: symbol for symbol in parsed.symbols}
    assert parsed.module_name == "package.module"
    assert by_name["package.module.Public"].kind == "class"
    assert by_name["package.module.Public.Nested"].kind == "class"
    assert by_name["package.module.Public.name"].kind == "property"
    assert by_name["package.module.Public.execute"].kind == "async_method"
    assert by_name["package.module.Public.execute.nested_call"].kind == "async_function"
    assert by_name["package.module.run.inner"].kind == "function"
    assert by_name["package.module.CONSTANT"].kind == "constant"
    assert by_name["package.module.value"].kind == "variable"
    assert "a: int, /" in (by_name["package.module.run"].signature or "")
    assert "**kwargs: object" in (by_name["package.module.run"].signature or "")
    assert by_name["package.module.Public"].docstring == "Class docs."
    assert by_name["package.module.Public"].is_exported is True
    assert by_name["package.module.value"].is_exported is False
    assert by_name["package.module.Public.name"].is_exported is False
    assert (
        by_name["package.module.run"].location.end_line
        > by_name["package.module.run"].location.start_line
    )


def test_import_representation_and_module_derivation() -> None:
    parsed = PythonAstParser().parse("repo", "tests/unit/test_module.py", SOURCE)
    assert parsed.module_name == "tests.unit.test_module"
    assert [
        (item.module, item.imported_names, item.alias, item.level) for item in parsed.imports
    ] == [
        ("os", [], "operating_system", 0),
        ("helpers", ["first"], None, 1),
        ("helpers", ["second"], "other", 1),
    ]


def test_dynamic_all_falls_back_to_public_names() -> None:
    parsed = PythonAstParser().parse(
        "repo", "module.py", "__all__ = make_all()\ndef public(): pass\n"
    )
    public = next(symbol for symbol in parsed.symbols if symbol.name == "public")
    assert public.is_exported is True


def test_tuple_all_and_control_flow_nested_definition() -> None:
    source = '__all__ = ("selected",)\nif True:\n    def selected(): pass\n    def hidden(): pass\n'
    parsed = PythonAstParser().parse("repo", "module.py", source)
    exports = {symbol.name: symbol.is_exported for symbol in parsed.symbols}
    assert exports["selected"] is True
    assert exports["hidden"] is False
