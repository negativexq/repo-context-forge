from pathlib import Path

import pytest

from repo_context_forge.config import Settings, WorkspaceConfig
from repo_context_forge.core.exceptions import PythonSourceParseError, PythonSymbolNotFound
from repo_context_forge.core.factories import create_python_symbol_service


@pytest.fixture
def symbol_service(tmp_path: Path):
    (tmp_path / "src" / "package").mkdir(parents=True)
    (tmp_path / "src" / "package" / "service.py").write_text(
        "from pathlib import Path\n"
        "class Service:\n"
        "    def read(self, path: Path) -> str:\n"
        "        self.validate(path)\n"
        "        return load(path)\n"
        "    def validate(self, path: Path) -> None:\n"
        "        pass\n"
        "def load(path: Path) -> str:\n"
        "    return path.read_text()\n"
        "# load in comment\n"
        "TEXT = 'load in string'\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "package" / "broken.py").write_text("def broken(:\n", encoding="utf-8")
    config = Settings(workspaces={"repo": WorkspaceConfig(path=tmp_path)})
    return create_python_symbol_service(config)


def test_listing_lookup_definitions_and_parse_failures(symbol_service) -> None:
    result = symbol_service.list_symbols("repo")
    assert any(symbol.qualified_name == "package.service.Service.read" for symbol in result.symbols)
    assert result.files_scanned == 2
    assert result.parse_failures[0].relative_path == "src/package/broken.py"
    definitions = symbol_service.find_symbol_definitions("repo", "load")
    assert [symbol.qualified_name for symbol in definitions.symbols] == ["package.service.load"]
    symbol = symbol_service.get_symbol("repo", "package.service.Service")
    assert symbol.location.relative_path == "src/package/service.py"
    with pytest.raises(PythonSymbolNotFound):
        symbol_service.get_symbol("repo", "package.service.Missing")
    with pytest.raises(PythonSourceParseError):
        symbol_service.list_symbols("repo", relative_path="src/package/broken.py")


def test_references_exclude_comments_strings_and_include_static_kinds(symbol_service) -> None:
    result = symbol_service.find_symbol_references("repo", "load")
    assert [(item.line_number, item.reference_kind) for item in result.references] == [
        (5, "call"),
        (8, "definition"),
    ]
    path_references = symbol_service.find_symbol_references("repo", "Path")
    assert {item.reference_kind for item in path_references.references} >= {"import", "annotation"}


def test_symbol_source_callers_callees_and_imports(symbol_service) -> None:
    source = symbol_service.get_symbol_source("repo", "package.service.Service.read")
    assert source.content.startswith("    def read")
    assert "def validate" not in source.content
    truncated = symbol_service.get_symbol_source(
        "repo", "package.service.Service.read", max_chars=12
    )
    assert truncated.truncated is True
    callers = symbol_service.get_callers("repo", "load")
    assert [item.line_number for item in callers.references] == [5]
    callees = symbol_service.get_callees("repo", "package.service.Service.read")
    assert [item.symbol_name for item in callees.references] == ["self.validate", "load"]
    imports = symbol_service.get_module_imports("repo", "src/package/service.py")
    assert imports[0].module == "pathlib"
