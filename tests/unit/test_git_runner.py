"""Safety controls for the narrow Git subprocess boundary."""

import subprocess
from pathlib import Path

import pytest

from repo_context_forge.core.exceptions import GitOperationNotAllowed
from repo_context_forge.infrastructure import GitCommandRunner
from repo_context_forge.models import Workspace


def test_runner_uses_argument_list_controlled_environment_and_shell_false(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured: dict[str, object] = {}

    def fake_run(arguments: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured["arguments"] = arguments
        captured.update(kwargs)
        return subprocess.CompletedProcess(arguments, 0, "ok", "")

    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/git")
    monkeypatch.setattr("subprocess.run", fake_run)
    result = GitCommandRunner().run(
        Workspace(name="repo", root=tmp_path), ["status", "--porcelain=v2", "-z"]
    )
    assert result.stdout == "ok"
    assert captured["arguments"] == ["/usr/bin/git", "status", "--porcelain=v2", "-z"]
    assert captured["cwd"] == tmp_path
    assert captured["shell"] is False
    environment = captured["env"]
    assert isinstance(environment, dict)
    assert environment["GIT_TERMINAL_PROMPT"] == "0"


@pytest.mark.parametrize(
    "arguments",
    [
        ["commit", "-m", "bad"],
        ["status", "--git-dir=/tmp/x"],
        ["status", "--short"],
        ["-c", "x=y", "status"],
    ],
)
def test_runner_rejects_mutation_and_dangerous_options(
    tmp_path: Path, arguments: list[str]
) -> None:
    with pytest.raises(GitOperationNotAllowed):
        GitCommandRunner().run(Workspace(name="repo", root=tmp_path), arguments)
