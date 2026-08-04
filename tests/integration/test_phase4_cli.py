"""Phase 4 CLI commands over a temporary repository."""

import subprocess
from pathlib import Path

from typer.testing import CliRunner

from repo_context_forge.cli.main import app

runner = CliRunner()


def _git(root: Path, *arguments: str) -> None:
    subprocess.run(["git", *arguments], cwd=root, check=True, capture_output=True)


def test_dependency_and_git_cli_commands(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies=["fastapi", "redis>=5"]\n', encoding="utf-8"
    )
    source = tmp_path / "app.py"
    source.write_text("import redis\ndef run():\n    return redis.get('key')\n", encoding="utf-8")
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.name", "Fixture User")
    _git(tmp_path, "config", "user.email", "fixture@example.invalid")
    _git(tmp_path, "add", "pyproject.toml", "app.py")
    _git(tmp_path, "commit", "-m", "initial")
    source.write_text("import redis\ndef run():\n    return redis.get('other')\n", encoding="utf-8")
    _git(tmp_path, "add", "app.py")
    _git(tmp_path, "commit", "-m", "modify run")
    config = tmp_path / "config.yaml"
    config.write_text(f"workspaces:\n  repo:\n    path: {tmp_path}\n", encoding="utf-8")
    prefix = ["--config", str(config)]
    commands = [
        ["dependencies", "list", "repo"],
        ["dependencies", "graph", "repo"],
        ["dependencies", "cycles", "repo"],
        ["dependencies", "integrations", "repo"],
        ["dependencies", "module", "repo", "app"],
        ["dependencies", "usage", "repo", "redis"],
        ["git", "state", "repo"],
        ["git", "status", "repo"],
        ["git", "log", "repo", "--limit", "1"],
        ["git", "changed-files", "repo"],
        ["git", "compare", "repo", "HEAD~1", "HEAD"],
        ["git", "file-history", "repo", "app.py"],
        ["git", "changed-symbols", "repo"],
    ]
    for command in commands:
        result = runner.invoke(app, [*prefix, *command])
        assert result.exit_code == 0, f"{command}: {result.output}"
    invalid = runner.invoke(app, [*prefix, "git", "compare", "repo", "--bad", "HEAD"])
    assert invalid.exit_code != 0
