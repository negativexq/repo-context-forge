from importlib.metadata import version

from typer.testing import CliRunner

from repo_context_forge import __version__
from repo_context_forge.cli.main import app

runner = CliRunner()


def test_package_import() -> None:
    assert __version__ == "0.2.0a1"


def test_installed_metadata_uses_package_version() -> None:
    assert version("repo-context-forge") == __version__


def test_version_command() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_doctor_command() -> None:
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0
    assert "Python:" in result.stdout
    assert "Configuration import: ok" in result.stdout
