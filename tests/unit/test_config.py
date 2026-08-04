from pathlib import Path

import pytest

from repo_context_forge.config import ConfigurationError, WorkspaceConfig, load_config


def test_valid_yaml_configuration(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        "app:\n  log_level: debug\nsecurity:\n  max_file_size_bytes: 42\n",
        encoding="utf-8",
    )
    settings = load_config(path)
    assert settings.app.log_level == "DEBUG"
    assert settings.security.max_file_size_bytes == 42


def test_default_configuration_values() -> None:
    settings = load_config(None)
    assert settings.app.log_level == "INFO"
    assert settings.workspaces == {}
    assert settings.security.max_file_size_bytes == 1_000_000
    assert settings.security.max_tree_entries == 2_000
    assert settings.security.default_tree_depth == 4
    assert "**/.git/**" in settings.security.denied_patterns


def test_typed_workspace_configuration_and_empty_map_compatibility(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("workspaces:\n  example:\n    path: ~/example\n", encoding="utf-8")
    settings = load_config(path)
    assert isinstance(settings.workspaces["example"], WorkspaceConfig)
    assert settings.workspaces["example"].path == Path("~/example")
    assert load_config(None).workspaces == {}


def test_invalid_workspace_definition_and_limits_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("workspaces:\n  'bad name':\n    path: /tmp\n", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_config(path)
    path.write_text("security:\n  max_tree_entries: 0\n", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_config(path)


def test_negative_file_size_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("security:\n  max_file_size_bytes: -1\n", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_config(path)


def test_invalid_log_level_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("app:\n  log_level: TRACE\n", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_config(path)


def test_malformed_yaml_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("app: [broken\n", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_config(path)
