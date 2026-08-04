"""Strict read-only subprocess boundary for local Git metadata."""

import os
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass

from repo_context_forge.core.exceptions import (
    GitCommandFailed,
    GitNotAvailable,
    GitOperationNotAllowed,
)
from repo_context_forge.models import Workspace

_ALLOWED_SUBCOMMANDS = {
    "rev-parse",
    "status",
    "log",
    "show",
    "diff",
    "diff-tree",
    "merge-base",
    "ls-files",
}
_BLOCKED_OPTIONS = {
    "-c",
    "--config-env",
    "--exec-path",
    "--work-tree",
    "--git-dir",
}
_ALLOWED_EXACT_OPTIONS: dict[str, set[str]] = {
    "rev-parse": {"--show-toplevel", "--verify", "--abbrev-ref"},
    "status": {"--porcelain=v2", "-z"},
    "log": {"--follow", "--"},
    "show": {"-s"},
    "diff": {"--name-status", "--numstat", "-z", "-M", "--unified=0", "--no-color", "--"},
    "diff-tree": {"--root", "--no-commit-id", "-r", "--name-status", "--numstat", "-z", "-M"},
    "merge-base": set(),
    "ls-files": {"-z", "--error-unmatch", "--"},
}
_ALLOWED_OPTION_PREFIXES: dict[str, tuple[str, ...]] = {
    "status": ("--untracked-files=",),
    "log": ("--max-count=", "--format="),
    "show": ("--format=",),
}


@dataclass(frozen=True, slots=True)
class CompletedGitCommand:
    stdout: str
    stderr: str
    return_code: int


class GitCommandRunner:
    """Execute only allowlisted Git metadata commands in one workspace root."""

    def run(
        self,
        workspace: Workspace,
        arguments: Sequence[str],
        *,
        timeout_seconds: float = 10.0,
        max_output_chars: int = 1_000_000,
    ) -> CompletedGitCommand:
        if not arguments or arguments[0] not in _ALLOWED_SUBCOMMANDS:
            raise GitOperationNotAllowed("Git operation is not in the read-only allowlist")
        if timeout_seconds <= 0 or max_output_chars <= 0:
            raise GitOperationNotAllowed("Git execution bounds must be positive")
        for argument in arguments:
            option = argument.split("=", 1)[0]
            if option in _BLOCKED_OPTIONS:
                raise GitOperationNotAllowed("Git option is not allowed")
            if "\0" in argument or "\n" in argument or "\r" in argument:
                raise GitOperationNotAllowed("Git arguments contain invalid control characters")
        self._validate_options(arguments)
        executable = shutil.which("git")
        if executable is None:
            raise GitNotAvailable("Git executable is not available")
        environment = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
        }
        try:
            completed = subprocess.run(
                [executable, *arguments],
                cwd=workspace.root,
                env=environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise GitCommandFailed("Git operation timed out") from exc
        stdout = completed.stdout[:max_output_chars]
        stderr = completed.stderr[:max_output_chars]
        if len(completed.stdout) > max_output_chars or len(completed.stderr) > max_output_chars:
            raise GitCommandFailed("Git operation exceeded the output limit")
        return CompletedGitCommand(stdout=stdout, stderr=stderr, return_code=completed.returncode)

    @staticmethod
    def _validate_options(arguments: Sequence[str]) -> None:
        subcommand = arguments[0]
        after_separator = False
        for argument in arguments[1:]:
            if argument == "--":
                after_separator = True
                continue
            if after_separator or not argument.startswith("-"):
                continue
            if argument in _ALLOWED_EXACT_OPTIONS[subcommand]:
                continue
            if argument.startswith(_ALLOWED_OPTION_PREFIXES.get(subcommand, ())):
                continue
            raise GitOperationNotAllowed("Git option is not in the read-only allowlist")
