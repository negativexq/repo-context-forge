"""Deterministic lexical search over security-approved repository files."""

import re
from collections.abc import Callable, Iterator, Sequence

from repo_context_forge.models import (
    EnvironmentVariableReference,
    EnvironmentVariableResult,
    FileInfo,
    SearchMatch,
    SearchResult,
)

from .exceptions import (
    BinaryFileNotSupported,
    InvalidSearchLimit,
    InvalidSearchPattern,
    InvalidSearchQuery,
    SearchPatternTooLong,
)
from .repository import RepositoryService

MAX_REGEX_PATTERN_CHARS = 500
MAX_REGEX_LINE_CHARS = 10_000
DEFAULT_LINE_CHARS = 500
OccurrenceFinder = Callable[[str], Iterator[tuple[int, int, str]]]

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ENV_PATTERNS = (
    ("os.getenv", re.compile(r"\bos\.getenv\(\s*(['\"])([A-Za-z_][A-Za-z0-9_]*)\1")),
    (
        "os.environ[index]",
        re.compile(r"\bos\.environ\s*\[\s*(['\"])([A-Za-z_][A-Za-z0-9_]*)\1\s*\]"),
    ),
    (
        "os.environ.get",
        re.compile(r"\bos\.environ\.get\(\s*(['\"])([A-Za-z_][A-Za-z0-9_]*)\1"),
    ),
    ("shell-braced", re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")),
    ("shell", re.compile(r"(?<![$\w])\$([A-Za-z_][A-Za-z0-9_]*)")),
    ("env-prefix", re.compile(r"\benv:([A-Za-z_][A-Za-z0-9_]*)\b")),
)

_CONFIG_NAMES = {
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "requirements-dev.txt",
    "uv.lock",
    "poetry.lock",
    "Pipfile",
    "Pipfile.lock",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
    "Makefile",
    "tox.ini",
    "pytest.ini",
    "mypy.ini",
    "ruff.toml",
    ".pre-commit-config.yaml",
}
_CONFIG_SUFFIXES = {".toml", ".yaml", ".yml", ".ini", ".cfg"}


class CodeSearchService:
    """Perform bounded lexical searches without shell commands or subprocesses."""

    def __init__(self, repository: RepositoryService) -> None:
        self._repository = repository

    def search_text(
        self,
        workspace: str,
        query: str,
        *,
        include_patterns: Sequence[str] | None = None,
        exclude_patterns: Sequence[str] | None = None,
        case_sensitive: bool = False,
        max_results: int = 100,
        max_line_chars: int = DEFAULT_LINE_CHARS,
    ) -> SearchResult:
        if not query.strip():
            raise InvalidSearchQuery("search query must not be empty")
        self._validate_limits(max_results, max_line_chars)
        needle = query if case_sensitive else query.casefold()

        def occurrences(line: str) -> Iterator[tuple[int, int, str]]:
            haystack = line if case_sensitive else line.casefold()
            start = 0
            while (column := haystack.find(needle, start)) >= 0:
                end = column + len(query)
                yield column, end, line[column:end]
                start = max(end, column + 1)

        return self._search(
            workspace,
            query,
            occurrences,
            include_patterns,
            exclude_patterns,
            max_results,
            max_line_chars,
        )

    def search_regex(
        self,
        workspace: str,
        pattern: str,
        *,
        include_patterns: Sequence[str] | None = None,
        exclude_patterns: Sequence[str] | None = None,
        case_sensitive: bool = True,
        max_results: int = 100,
        max_line_chars: int = DEFAULT_LINE_CHARS,
    ) -> SearchResult:
        if not pattern:
            raise InvalidSearchQuery("search pattern must not be empty")
        if len(pattern) > MAX_REGEX_PATTERN_CHARS:
            raise SearchPatternTooLong("regular expression exceeds maximum length")
        self._validate_limits(max_results, max_line_chars)
        try:
            compiled = re.compile(pattern, 0 if case_sensitive else re.IGNORECASE)
        except re.error as exc:
            raise InvalidSearchPattern("regular expression is invalid") from exc

        def occurrences(line: str) -> Iterator[tuple[int, int, str]]:
            bounded = line[:MAX_REGEX_LINE_CHARS]
            for match in compiled.finditer(bounded):
                yield match.start(), match.end(), match.group(0)

        return self._search(
            workspace,
            pattern,
            occurrences,
            include_patterns,
            exclude_patterns,
            max_results,
            max_line_chars,
        )

    def find_definitions(
        self, workspace: str, name: str, *, max_results: int = 100
    ) -> SearchResult:
        self._validate_identifier(name)
        escaped = re.escape(name)
        pattern = (
            rf"^\s*(?:(?:async\s+)?def|class|function|interface|type|const)\s+{escaped}\b"
            rf"|^\s*{escaped}\s*(?::[^=]+)?="
        )
        return self.search_regex(workspace, pattern, max_results=max_results)

    def find_references(self, workspace: str, name: str, *, max_results: int = 200) -> SearchResult:
        self._validate_identifier(name)
        return self.search_regex(
            workspace,
            rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])",
            max_results=max_results,
        )

    def find_environment_variables(
        self, workspace: str, *, max_results: int = 200
    ) -> EnvironmentVariableResult:
        if max_results <= 0:
            raise InvalidSearchLimit("search result limit must be positive")
        references: list[EnvironmentVariableReference] = []
        files_scanned = 0
        for file_info in self._repository.iter_repository_files(workspace):
            files_scanned += 1
            try:
                lines = self._repository.iter_file_lines(workspace, file_info.relative_path)
                for line_number, line in lines:
                    seen: set[tuple[str, int]] = set()
                    for style, pattern in _ENV_PATTERNS:
                        for match in pattern.finditer(line):
                            group = 2 if style.startswith("os.") else 1
                            variable = match.group(group)
                            identity = (variable, match.start())
                            if identity in seen:
                                continue
                            seen.add(identity)
                            references.append(
                                EnvironmentVariableReference(
                                    workspace=workspace,
                                    relative_path=file_info.relative_path,
                                    line_number=line_number,
                                    variable_name=variable,
                                    reference_style=style,
                                    line_text=self._bound_line(line, DEFAULT_LINE_CHARS),
                                )
                            )
                            if len(references) > max_results:
                                return EnvironmentVariableResult(
                                    references=references[:max_results],
                                    truncated=True,
                                    files_scanned=files_scanned,
                                )
            except BinaryFileNotSupported:
                continue
        return EnvironmentVariableResult(
            references=references,
            truncated=False,
            files_scanned=files_scanned,
        )

    def find_config_files(self, workspace: str, *, limit: int = 200) -> list[FileInfo]:
        if limit <= 0:
            raise InvalidSearchLimit("config file limit must be positive")
        matches: list[FileInfo] = []
        for file_info in self._repository.iter_repository_files(workspace):
            path_parts = file_info.relative_path.split("/")
            is_requirement = file_info.name.startswith("requirements-") and file_info.name.endswith(
                ".txt"
            )
            is_config_json = file_info.suffix == ".json" and "config" in path_parts[:-1]
            if (
                file_info.name in _CONFIG_NAMES
                or is_requirement
                or file_info.suffix in _CONFIG_SUFFIXES
                or is_config_json
            ):
                matches.append(file_info)
        return matches[:limit]

    def _search(
        self,
        workspace: str,
        query: str,
        occurrences: OccurrenceFinder,
        include_patterns: Sequence[str] | None,
        exclude_patterns: Sequence[str] | None,
        max_results: int,
        max_line_chars: int,
    ) -> SearchResult:
        matches: list[SearchMatch] = []
        files_scanned = 0
        matched_files: set[str] = set()
        for file_info in self._repository.iter_repository_files(
            workspace,
            include_patterns=include_patterns,
            exclude_patterns=exclude_patterns,
        ):
            files_scanned += 1
            try:
                lines = self._repository.iter_file_lines(workspace, file_info.relative_path)
                for line_number, line in lines:
                    for start, end, match_text in occurrences(line):
                        matched_files.add(file_info.relative_path)
                        matches.append(
                            SearchMatch(
                                workspace=workspace,
                                relative_path=file_info.relative_path,
                                line_number=line_number,
                                column_start=start,
                                column_end=end,
                                line_text=self._bound_line(line, max_line_chars),
                                match_text=match_text,
                            )
                        )
                        if len(matches) > max_results:
                            return SearchResult(
                                query=query,
                                matches=matches[:max_results],
                                truncated=True,
                                files_scanned=files_scanned,
                                files_matched=len(matched_files),
                            )
            except BinaryFileNotSupported:
                continue
        return SearchResult(
            query=query,
            matches=matches,
            truncated=False,
            files_scanned=files_scanned,
            files_matched=len(matched_files),
        )

    @staticmethod
    def _bound_line(line: str, max_chars: int) -> str:
        return line.rstrip("\r\n")[:max_chars]

    @staticmethod
    def _validate_limits(max_results: int, max_line_chars: int) -> None:
        if max_results <= 0 or max_line_chars <= 0:
            raise InvalidSearchLimit("search limits must be positive")

    @staticmethod
    def _validate_identifier(name: str) -> None:
        if not _IDENTIFIER.fullmatch(name):
            raise InvalidSearchQuery("symbol name must be a valid identifier")
