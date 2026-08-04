"""Conservative validation of model-produced source citations."""

import re

from repo_context_forge.models.agent import AgentSourceReference, UnsupportedClaim

_CITATION = re.compile(
    r"Source: (?P<path>[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*)"
    r"(?::(?P<start>[1-9][0-9]*)(?:-(?P<end>[1-9][0-9]*))?)?"
    r"(?=$|[\s),.;])"
)
_UNSAFE_CITATION = re.compile(r"Source: (?:/|[A-Za-z]:[\\/])[^\n]+")


class GroundingValidator:
    def validate(
        self,
        answer: str,
        observed: list[AgentSourceReference],
        *,
        require_sources: bool,
    ) -> tuple[str, list[AgentSourceReference], list[str], list[UnsupportedClaim]]:
        accepted: dict[tuple[str, int | None, int | None], AgentSourceReference] = {}
        unsupported: list[UnsupportedClaim] = []
        by_path: dict[str, list[AgentSourceReference]] = {}
        for source in observed:
            by_path.setdefault(source.relative_path, []).append(source)
        for match in _CITATION.finditer(answer):
            path = match.group("path")
            start = int(match.group("start")) if match.group("start") else None
            end = int(match.group("end")) if match.group("end") else start
            matched = self._matching_source(by_path.get(path, []), start, end)
            if matched is None:
                unsupported.append(
                    UnsupportedClaim(
                        claim=match.group(0), reason="citation was not present in observed evidence"
                    )
                )
            else:
                accepted[(matched.relative_path, matched.start_line, matched.end_line)] = matched
        for match in _UNSAFE_CITATION.finditer(answer):
            unsupported.append(
                UnsupportedClaim(
                    claim=match.group(0), reason="absolute source citations are not allowed"
                )
            )
        warnings: list[str] = []
        if require_sources and not accepted and observed:
            appendix = "\n\nSources used:\n" + "\n".join(
                f"- {_format_source(source)}" for source in observed
            )
            answer += appendix
            accepted = {
                (source.relative_path, source.start_line, source.end_line): source
                for source in observed
            }
            warnings.append("source citations were appended deterministically from tool evidence")
        elif require_sources and not observed:
            warnings.append("answer has no observed repository source evidence")
        if unsupported:
            warnings.append("one or more model citations were not supported by observed evidence")
        sources = sorted(
            accepted.values(),
            key=lambda source: (
                source.relative_path,
                source.start_line or 0,
                source.end_line or 0,
            ),
        )
        return answer, sources, warnings, unsupported

    @staticmethod
    def _matching_source(
        candidates: list[AgentSourceReference], start: int | None, end: int | None
    ) -> AgentSourceReference | None:
        if start is None:
            return candidates[0] if candidates else None
        for source in candidates:
            if source.start_line is None:
                continue
            observed_end = source.end_line or source.start_line
            requested_end = end or start
            if source.start_line <= start and requested_end <= observed_end:
                return source
        return None


def _format_source(source: AgentSourceReference) -> str:
    suffix = ""
    if source.start_line is not None:
        suffix = f":{source.start_line}"
        if source.end_line is not None and source.end_line != source.start_line:
            suffix += f"-{source.end_line}"
    return f"Source: {source.relative_path}{suffix}"
