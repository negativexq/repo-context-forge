from pathlib import Path

import pytest
from pydantic import ValidationError

from repo_context_forge.config import ContextConfig, Settings, WorkspaceConfig
from repo_context_forge.core.exceptions import ContextOutputError
from repo_context_forge.core.factories import create_context_pack_writer


def test_context_configuration_defaults_and_custom_values() -> None:
    defaults = Settings().context
    assert defaults.output_root == Path(".context-output")
    assert defaults.max_files_per_pack == 5_000
    custom = ContextConfig(
        output_root=Path("/tmp/output"),
        max_files_per_pack=10,
        max_symbols_per_pack=20,
        max_source_references_per_section=5,
        max_markdown_chars_per_file=1_000,
        include_git_history=False,
        recent_commit_limit=3,
    )
    assert custom.include_git_history is False


@pytest.mark.parametrize(
    "field",
    [
        "max_files_per_pack",
        "max_symbols_per_pack",
        "max_source_references_per_section",
        "max_markdown_chars_per_file",
        "recent_commit_limit",
    ],
)
def test_context_configuration_rejects_non_positive_bounds(field: str) -> None:
    with pytest.raises(ValidationError):
        ContextConfig(**{field: 0})


def test_context_output_inside_analyzed_workspace_is_rejected(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    repository.mkdir()
    config = Settings(
        workspaces={"repo": WorkspaceConfig(path=repository)},
        context=ContextConfig(output_root=repository / ".context-output"),
    )
    with pytest.raises(ContextOutputError):
        create_context_pack_writer(config)
