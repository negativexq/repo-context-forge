import json
from pathlib import Path

from typer.testing import CliRunner

from repo_context_forge import __version__
from repo_context_forge.cli.main import app

runner = CliRunner()


def test_context_cli_generate_validate_read_freshness_and_bundle(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    output = tmp_path / "output"
    repository.mkdir()
    (repository / "README.md").write_text("# CLI Fixture\n", encoding="utf-8")
    (repository / "service.py").write_text("class Service:\n    pass\n", encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text(
        f"workspaces:\n  repo:\n    path: {repository}\ncontext:\n  output_root: {output}\n",
        encoding="utf-8",
    )
    prefix = ["--config", str(config), "context"]
    commands = [
        ["generate", "repo"],
        ["validate", "repo"],
        ["freshness", "repo"],
        ["manifest", "repo"],
        ["list", "repo"],
        ["read", "repo", "agent-handoff.md", "--max-chars", "100"],
        [
            "bundle",
            "repo",
            "service-task",
            "--objective",
            "Understand Service",
            "--term",
            "Service",
            "--file",
            "service.py",
        ],
    ]
    for command in commands:
        result = runner.invoke(app, [*prefix, *command])
        assert result.exit_code == 0, f"{command}: {result.output}"
    manifest = json.loads((output / "repo/manifest.json").read_text(encoding="utf-8"))
    assert manifest["generator_version"] == __version__
    unsafe = runner.invoke(app, [*prefix, "read", "repo", "../README.md"])
    assert unsafe.exit_code != 0
    invalid_bundle = runner.invoke(
        app,
        [*prefix, "bundle", "repo", "../bad", "--objective", "Inspect Service"],
    )
    assert invalid_bundle.exit_code != 0
