"""Read-only local Git metadata and changed-symbol analysis."""

from pathlib import Path

from repo_context_forge.infrastructure import CompletedGitCommand, GitCommandRunner
from repo_context_forge.models import (
    GitChangedFile,
    GitCommitList,
    GitFileHistoryEntry,
    GitRepositoryState,
    GitRevisionComparison,
    GitStatusResult,
    PythonSymbol,
    Workspace,
)
from repo_context_forge.parsing import (
    parse_commit_records,
    parse_name_status,
    parse_numstat,
    parse_porcelain_v2,
    parse_zero_context_ranges,
)

from .exceptions import (
    GitCommandFailed,
    GitResultLimitExceeded,
    InvalidGitRevision,
    NotAGitRepository,
    RepositoryContextForgeError,
)
from .repository import RepositoryService
from .symbols import PythonSymbolService
from .workspaces import WorkspaceRegistry

_LOG_FORMAT = "%H%x1f%h%x1f%an%x1f%aI%x1f%s%x1f%P%x1e"
_MAX_REVISION_CHARS = 200


class GitAnalysisService:
    """Compose safe Git metadata operations and secured symbol analysis."""

    def __init__(
        self,
        registry: WorkspaceRegistry,
        repository: RepositoryService,
        symbols: PythonSymbolService,
        runner: GitCommandRunner,
    ) -> None:
        self._registry = registry
        self._repository = repository
        self._symbols = symbols
        self._runner = runner

    def get_repository_state(self, workspace: str) -> GitRepositoryState:
        selected = self._registry.get_workspace(workspace)
        top = self._runner.run(selected, ["rev-parse", "--show-toplevel"])
        if top.return_code != 0 or not self._is_workspace_top(selected, top.stdout):
            return GitRepositoryState(
                workspace=workspace,
                is_git_repository=False,
                branch=None,
                head_commit=None,
                is_dirty=False,
                detached_head=False,
            )
        head = self._runner.run(selected, ["rev-parse", "--verify", "HEAD"])
        branch_result = self._runner.run(selected, ["rev-parse", "--abbrev-ref", "HEAD"])
        branch = branch_result.stdout.strip() if branch_result.return_code == 0 else "HEAD"
        status = self._required(
            selected,
            ["status", "--porcelain=v2", "-z", "--untracked-files=all"],
        )
        detached = branch == "HEAD"
        return GitRepositoryState(
            workspace=workspace,
            is_git_repository=True,
            branch=None if detached else branch,
            head_commit=head.stdout.strip() if head.return_code == 0 else None,
            is_dirty=bool(status.stdout),
            detached_head=detached,
        )

    def get_status(self, workspace: str, *, include_untracked: bool = True) -> GitStatusResult:
        selected = self._require_repository(workspace)
        mode = "all" if include_untracked else "no"
        output = self._required(
            selected, ["status", "--porcelain=v2", "-z", f"--untracked-files={mode}"]
        )
        return GitStatusResult(
            state=self.get_repository_state(workspace),
            files=[item for item in parse_porcelain_v2(output.stdout) if item.status != "ignored"],
        )

    def get_recent_commits(self, workspace: str, *, limit: int = 20) -> GitCommitList:
        self._positive(limit)
        selected = self._require_repository(workspace)
        output = self._required(
            selected,
            ["log", f"--max-count={limit + 1}", f"--format={_LOG_FORMAT}"],
        )
        commits = parse_commit_records(output.stdout)
        return GitCommitList(
            workspace=workspace,
            commits=commits[:limit],
            truncated=len(commits) > limit,
        )

    def get_changed_files(
        self,
        workspace: str,
        *,
        revision: str = "HEAD",
        parent: int = 1,
        max_results: int = 500,
    ) -> list[GitChangedFile]:
        self._positive(max_results)
        if parent <= 0:
            raise InvalidGitRevision("Git parent index must be positive")
        selected = self._require_repository(workspace)
        resolved = self._validate_revision(selected, revision)
        parents_output = self._required(selected, ["show", "-s", "--format=%P", resolved])
        parents = parents_output.stdout.strip().split()
        if parents:
            if parent > len(parents):
                raise InvalidGitRevision("Git parent index does not exist")
            output = self._required(
                selected,
                ["diff", "--name-status", "-z", "-M", parents[parent - 1], resolved],
            )
            stats_output = self._required(
                selected,
                ["diff", "--numstat", "-z", "-M", parents[parent - 1], resolved],
            )
        else:
            output = self._required(
                selected,
                [
                    "diff-tree",
                    "--root",
                    "--no-commit-id",
                    "-r",
                    "--name-status",
                    "-z",
                    "-M",
                    resolved,
                ],
            )
            stats_output = self._required(
                selected,
                [
                    "diff-tree",
                    "--root",
                    "--no-commit-id",
                    "-r",
                    "--numstat",
                    "-z",
                    "-M",
                    resolved,
                ],
            )
        return self._merge_stats(parse_name_status(output.stdout), stats_output.stdout)[
            :max_results
        ]

    def compare_revisions(
        self,
        workspace: str,
        base_revision: str,
        target_revision: str,
        *,
        max_results: int = 1_000,
    ) -> GitRevisionComparison:
        self._positive(max_results)
        selected = self._require_repository(workspace)
        base = self._validate_revision(selected, base_revision)
        target = self._validate_revision(selected, target_revision)
        output = self._required(selected, ["diff", "--name-status", "-z", "-M", base, target])
        stats = self._required(selected, ["diff", "--numstat", "-z", "-M", base, target])
        files = self._merge_stats(parse_name_status(output.stdout), stats.stdout)
        merge_base_result = self._runner.run(selected, ["merge-base", base, target])
        merge_base = (
            merge_base_result.stdout.strip() if merge_base_result.return_code == 0 else None
        )
        return GitRevisionComparison(
            workspace=workspace,
            base_revision=base_revision,
            target_revision=target_revision,
            merge_base=merge_base,
            files=files[:max_results],
            truncated=len(files) > max_results,
        )

    def get_file_history(
        self,
        workspace: str,
        relative_path: str,
        *,
        limit: int = 20,
        follow_renames: bool = True,
    ) -> list[GitFileHistoryEntry]:
        self._positive(limit)
        selected = self._require_repository(workspace)
        normalized_path = self._repository.validate_repository_path(workspace, relative_path)
        arguments = ["log", f"--max-count={limit}", f"--format={_LOG_FORMAT}"]
        if follow_renames:
            arguments.append("--follow")
        arguments.extend(["--", normalized_path])
        commits = parse_commit_records(self._required(selected, arguments).stdout)
        return [
            GitFileHistoryEntry(commit=commit, relative_path=normalized_path) for commit in commits
        ]

    def get_recently_changed_symbols(
        self,
        workspace: str,
        *,
        base_revision: str = "HEAD~1",
        target_revision: str = "HEAD",
        max_results: int = 300,
    ) -> list[PythonSymbol]:
        self._positive(max_results)
        selected = self._require_repository(workspace)
        base = self._validate_revision(selected, base_revision)
        target = self._validate_revision(selected, target_revision)
        output = self._required(
            selected,
            ["diff", "--unified=0", "--no-color", base, target, "--", "*.py"],
        )
        ranges = parse_zero_context_ranges(output.stdout)
        symbols: list[PythonSymbol] = []
        for path in sorted(ranges):
            try:
                result = self._symbols.list_symbols(
                    workspace, relative_path=path, max_results=max_results
                )
            except RepositoryContextForgeError:
                continue
            for symbol in result.symbols:
                if any(
                    symbol.location.start_line <= end and symbol.location.end_line >= start
                    for start, end in ranges[path]
                ):
                    symbols.append(symbol)
        unique = {symbol.qualified_name: symbol for symbol in symbols}
        return sorted(unique.values(), key=lambda item: item.qualified_name)[:max_results]

    def _require_repository(self, workspace: str) -> Workspace:
        selected = self._registry.get_workspace(workspace)
        top = self._runner.run(selected, ["rev-parse", "--show-toplevel"])
        if top.return_code != 0 or not self._is_workspace_top(selected, top.stdout):
            raise NotAGitRepository("workspace root is not a Git repository top level")
        return selected

    def _validate_revision(self, workspace: Workspace, revision: str) -> str:
        if (
            not revision
            or len(revision) > _MAX_REVISION_CHARS
            or revision.startswith("-")
            or any(character in revision for character in "\0\n\r")
        ):
            raise InvalidGitRevision("Git revision is invalid")
        output = self._runner.run(workspace, ["rev-parse", "--verify", f"{revision}^{{commit}}"])
        if output.return_code != 0:
            raise InvalidGitRevision("Git revision cannot be resolved")
        return output.stdout.strip()

    def _required(self, workspace: Workspace, arguments: list[str]) -> CompletedGitCommand:
        output = self._runner.run(workspace, arguments)
        if output.return_code != 0:
            raise GitCommandFailed("read-only Git operation failed")
        return output

    @staticmethod
    def _is_workspace_top(workspace: Workspace, output: str) -> bool:
        try:
            return Path(output.strip()).resolve() == workspace.root.resolve()
        except OSError:
            return False

    @staticmethod
    def _positive(value: int) -> None:
        if value <= 0:
            raise GitResultLimitExceeded("Git result limit must be positive")

    @staticmethod
    def _merge_stats(files: list[GitChangedFile], output: str) -> list[GitChangedFile]:
        stats = parse_numstat(output)
        return [
            file.model_copy(
                update={
                    "additions": stats.get(file.relative_path, (None, None))[0],
                    "deletions": stats.get(file.relative_path, (None, None))[1],
                }
            )
            for file in files
        ]
