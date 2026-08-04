"""Deterministic source references extracted from normalized MCP results."""

import re
from pathlib import PurePosixPath

from repo_context_forge.models.agent import AgentSourceReference, AgentSourceType
from repo_context_forge.models.mcp import MCPToolResult

_SOURCE_LINE = re.compile(
    r"(?m)^Source: (?P<path>[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*)"
    r"(?::(?P<start>[1-9][0-9]*)(?:-(?P<end>[1-9][0-9]*))?)?$"
)
_PATH_KEYS = ("relative_path", "source_path", "relative_output_path")


class SourceExtractor:
    def __init__(self, max_sources: int = 100) -> None:
        self._max_sources = max_sources

    def extract(self, result: MCPToolResult) -> list[AgentSourceReference]:
        found: dict[tuple[str, int | None, int | None], AgentSourceReference] = {}
        self._walk(result.structured_content, result.qualified_name, found)
        for item in result.content:
            self._walk(item.data, result.qualified_name, found)
            if item.text:
                self._from_text(item.text, result.qualified_name, found)
        return sorted(
            found.values(),
            key=lambda source: (
                source.relative_path,
                source.start_line or 0,
                source.end_line or 0,
                source.tool_name,
            ),
        )[: self._max_sources]

    def _walk(
        self,
        value: object,
        tool_name: str,
        found: dict[tuple[str, int | None, int | None], AgentSourceReference],
    ) -> None:
        if isinstance(value, list):
            for item in value:
                self._walk(item, tool_name, found)
            return
        if not isinstance(value, dict):
            return
        path = next((value.get(key) for key in _PATH_KEYS if isinstance(value.get(key), str)), None)
        location = value.get("location")
        start = _positive_int(value.get("start_line")) or _positive_int(value.get("line_number"))
        end = _positive_int(value.get("end_line")) or start
        if isinstance(location, dict):
            if path is None and isinstance(location.get("relative_path"), str):
                path = location["relative_path"]
            start = _positive_int(location.get("start_line")) or start
            end = _positive_int(location.get("end_line")) or end or start
        if isinstance(path, str):
            self._add(path, start, end, tool_name, _source_type(tool_name), found)
        for child in value.values():
            if isinstance(child, (dict, list)):
                self._walk(child, tool_name, found)

    def _from_text(
        self,
        text: str,
        tool_name: str,
        found: dict[tuple[str, int | None, int | None], AgentSourceReference],
    ) -> None:
        for match in _SOURCE_LINE.finditer(text):
            start = int(match.group("start")) if match.group("start") else None
            end = int(match.group("end")) if match.group("end") else start
            self._add(match.group("path"), start, end, tool_name, "unknown", found)

    @staticmethod
    def _add(
        path: str,
        start: int | None,
        end: int | None,
        tool_name: str,
        source_type: AgentSourceType,
        found: dict[tuple[str, int | None, int | None], AgentSourceReference],
    ) -> None:
        normalized = PurePosixPath(path)
        if (
            normalized.is_absolute()
            or ".." in normalized.parts
            or "\\" in path
            or not path
            or (start is not None and end is not None and end < start)
        ):
            return
        key = (normalized.as_posix(), start, end)
        found.setdefault(
            key,
            AgentSourceReference(
                relative_path=normalized.as_posix(),
                start_line=start,
                end_line=end,
                source_type=source_type,
                tool_name=tool_name,
            ),
        )


def _positive_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _source_type(tool_name: str) -> AgentSourceType:
    if tool_name.startswith("symbols."):
        return "symbol"
    if tool_name.startswith("search."):
        return "search_match"
    if tool_name.startswith("dependencies."):
        return "dependency"
    if tool_name.startswith("git."):
        return "git"
    if tool_name.startswith("context."):
        return "context_artifact"
    if tool_name.startswith("repository."):
        return "file"
    return "unknown"
