from pathlib import Path

from typer.testing import CliRunner

from repo_context_forge.cli.main import app

runner = CliRunner()


def write_config(tmp_path: Path) -> Path:
    config = tmp_path / "config.yaml"
    config.write_text(
        f"workspaces:\n  repo:\n    path: {tmp_path.as_posix()}\n",
        encoding="utf-8",
    )
    return config


def test_workspace_list_and_repository_commands(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("one\ntwo\n", encoding="utf-8")
    config = write_config(tmp_path)
    listed = runner.invoke(app, ["--config", str(config), "workspace", "list"])
    assert listed.exit_code == 0
    assert listed.stdout.strip() == "repo"
    tree = runner.invoke(app, ["--config", str(config), "repo", "tree", "repo"])
    assert tree.exit_code == 0
    assert "README.md" in tree.stdout
    found = runner.invoke(app, ["--config", str(config), "repo", "find", "repo", "*.md"])
    assert found.exit_code == 0
    assert found.stdout.strip() == "README.md"
    read = runner.invoke(app, ["--config", str(config), "repo", "read", "repo", "README.md"])
    assert read.exit_code == 0
    assert read.stdout == "one\ntwo\n"
    ranged = runner.invoke(
        app, ["--config", str(config), "repo", "read-range", "repo", "README.md", "2", "2"]
    )
    assert ranged.exit_code == 0
    assert ranged.stdout == "two\n"
    metadata = runner.invoke(
        app, ["--config", str(config), "repo", "metadata", "repo", "README.md"]
    )
    assert metadata.exit_code == 0
    assert "size_bytes: 8" in metadata.stdout


def test_cli_failures_are_nonzero_and_safe(tmp_path: Path) -> None:
    config = write_config(tmp_path)
    missing = runner.invoke(app, ["--config", str(config), "repo", "tree", "missing"])
    assert missing.exit_code != 0
    assert "workspace not found" in missing.output
    denied_file = tmp_path / ".env"
    denied_file.write_text("secret", encoding="utf-8")
    denied = runner.invoke(app, ["--config", str(config), "repo", "read", "repo", ".env"])
    assert denied.exit_code != 0
    assert "denied" in denied.output
