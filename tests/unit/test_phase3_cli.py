from pathlib import Path

from typer.testing import CliRunner

from repo_context_forge.cli.main import app

runner = CliRunner()


def test_search_and_symbol_cli_commands(tmp_path: Path) -> None:
    source = tmp_path / "service.py"
    source.write_text(
        "import os\nclass Service:\n    def read(self):\n        return load()\n"
        "def load():\n    return os.getenv('URL')\n",
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text(f"workspaces:\n  repo:\n    path: {tmp_path}\n", encoding="utf-8")
    prefix = ["--config", str(config)]
    commands = [
        ["search", "text", "repo", "Service"],
        ["search", "regex", "repo", "Service|load"],
        ["search", "definitions", "repo", "Service"],
        ["search", "references", "repo", "load"],
        ["search", "env", "repo"],
        ["search", "config-files", "repo"],
        ["symbols", "list", "repo"],
        ["symbols", "find", "repo", "Service"],
        ["symbols", "get", "repo", "service.Service"],
        ["symbols", "references", "repo", "load"],
        ["symbols", "imports", "repo", "service.py"],
        ["symbols", "source", "repo", "service.Service.read"],
        ["symbols", "callers", "repo", "load"],
        ["symbols", "callees", "repo", "service.Service.read"],
    ]
    for command in commands:
        result = runner.invoke(app, [*prefix, *command])
        assert result.exit_code == 0, result.output
    invalid = runner.invoke(app, [*prefix, "search", "regex", "repo", "["])
    assert invalid.exit_code != 0
    missing = runner.invoke(app, [*prefix, "symbols", "get", "repo", "service.Missing"])
    assert missing.exit_code != 0
