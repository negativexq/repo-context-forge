from repo_context_forge.context_engine.selectors import classify_project, select_key_files
from repo_context_forge.models import (
    DependencyInventory,
    ExternalDependency,
    FileInfo,
    PythonSymbol,
    SourceLocation,
)


def _file(path: str) -> FileInfo:
    return FileInfo(
        workspace="repo",
        relative_path=path,
        name=path.rsplit("/", 1)[-1],
        suffix="." + path.rsplit(".", 1)[-1] if "." in path else "",
        size_bytes=1,
        is_directory=False,
    )


def test_key_file_scoring_is_deterministic_and_explained() -> None:
    files = [_file("src/app/main.py"), _file("README.md"), _file("src/many.py")]
    symbols = [
        PythonSymbol(
            workspace="repo",
            qualified_name=f"many.item{index}",
            name=f"item{index}",
            kind="function",
            location=SourceLocation(
                relative_path="src/many.py", start_line=index + 1, end_line=index + 1
            ),
            is_exported=True,
        )
        for index in range(4)
    ]
    selected = select_key_files(files, symbols)
    assert [item.file.relative_path for item in selected] == [
        "README.md",
        "src/app/main.py",
        "src/many.py",
    ]
    assert "exported Python" in selected[-1].reasons[0]


def test_fastapi_classification_is_an_explicit_inference() -> None:
    inventory = DependencyInventory(
        workspace="repo",
        dependencies=[
            ExternalDependency(
                name="FastAPI",
                normalized_name="fastapi",
                scope="runtime",
                source_kind="pyproject",
                relative_path="pyproject.toml",
            )
        ],
    )
    result = classify_project([_file("pyproject.toml"), _file("src/app/main.py")], inventory, [])
    assert result.primary_type == "python_service"
    assert result.is_inference is True
    assert result.evidence[0].relative_path == "pyproject.toml"
    assert "business" not in result.model_dump_json().lower()


def test_unknown_classification_is_acceptable() -> None:
    result = classify_project([_file("notes.txt")], DependencyInventory(workspace="repo"), [])
    assert result.primary_type == "unknown"
    assert result.confidence == "low"
