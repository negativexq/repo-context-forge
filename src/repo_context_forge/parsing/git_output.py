"""Pure parsers for Git machine-oriented output formats."""

from datetime import datetime

from repo_context_forge.models import (
    GitChangedFile,
    GitCommit,
    GitFileStatus,
    GitFileStatusCode,
)

_STATUS_CODES: dict[str, GitFileStatusCode] = {
    "M": "modified",
    "A": "added",
    "D": "deleted",
    "R": "renamed",
    "C": "copied",
    "U": "conflicted",
}


def parse_porcelain_v2(output: str) -> list[GitFileStatus]:
    """Parse NUL-delimited ``git status --porcelain=v2`` records."""
    records = output.split("\0")
    results: list[GitFileStatus] = []
    index = 0
    while index < len(records):
        record = records[index]
        index += 1
        if not record or record.startswith("# "):
            continue
        prefix = record[0]
        if prefix == "?":
            results.append(
                GitFileStatus(relative_path=record[2:], status="untracked", staged=False)
            )
        elif prefix == "!":
            results.append(GitFileStatus(relative_path=record[2:], status="ignored", staged=False))
        elif prefix == "1":
            parts = record.split(" ", 8)
            if len(parts) == 9:
                results.extend(_xy_status(parts[1], parts[8]))
        elif prefix == "2":
            parts = record.split(" ", 9)
            if len(parts) == 10:
                original = records[index] if index < len(records) else None
                index += 1
                results.extend(_xy_status(parts[1], parts[9], original))
        elif prefix == "u":
            parts = record.split(" ", 10)
            if len(parts) == 11:
                results.append(
                    GitFileStatus(relative_path=parts[10], status="conflicted", staged=True)
                )
    return sorted(results, key=lambda item: (item.relative_path, not item.staged, item.status))


def _xy_status(xy: str, path: str, original: str | None = None) -> list[GitFileStatus]:
    results: list[GitFileStatus] = []
    if len(xy) != 2:
        return results
    if xy[0] not in {".", " "}:
        results.append(
            GitFileStatus(
                relative_path=path,
                status=_status_code(xy[0]),
                staged=True,
                original_path=original,
            )
        )
    if xy[1] not in {".", " "}:
        results.append(
            GitFileStatus(
                relative_path=path,
                status=_status_code(xy[1]),
                staged=False,
                original_path=original,
            )
        )
    return results


def _status_code(code: str) -> GitFileStatusCode:
    return _STATUS_CODES.get(code, "unknown")


def parse_commit_records(output: str) -> list[GitCommit]:
    """Parse record/field-delimited commit metadata."""
    commits: list[GitCommit] = []
    for record in output.strip("\x1e\n").split("\x1e"):
        if not record.strip():
            continue
        fields = record.strip("\n").split("\x1f")
        if len(fields) != 6:
            continue
        commits.append(
            GitCommit(
                commit_hash=fields[0],
                short_hash=fields[1],
                author_name=fields[2],
                authored_at=datetime.fromisoformat(fields[3]),
                subject=fields[4],
                parent_hashes=fields[5].split() if fields[5] else [],
            )
        )
    return commits


def parse_name_status(output: str) -> list[GitChangedFile]:
    """Parse NUL-delimited ``--name-status -z`` output including renames."""
    fields = output.split("\0")
    results: list[GitChangedFile] = []
    index = 0
    while index < len(fields):
        status = fields[index]
        index += 1
        if not status or index >= len(fields):
            continue
        code = status[0]
        first = fields[index]
        index += 1
        if code in {"R", "C"} and index < len(fields):
            second = fields[index]
            index += 1
            results.append(
                GitChangedFile(
                    relative_path=second,
                    original_path=first,
                    change_type="renamed" if code == "R" else "copied",
                )
            )
        else:
            results.append(GitChangedFile(relative_path=first, change_type=_status_code(code)))
    return sorted(results, key=lambda item: item.relative_path)


def parse_numstat(output: str) -> dict[str, tuple[int | None, int | None]]:
    """Parse NUL-delimited numstat output, using the target path for renames."""
    fields = output.split("\0")
    results: dict[str, tuple[int | None, int | None]] = {}
    index = 0
    while index < len(fields):
        record = fields[index]
        index += 1
        if not record:
            continue
        parts = record.split("\t", 2)
        if len(parts) != 3:
            continue
        additions = int(parts[0]) if parts[0].isdigit() else None
        deletions = int(parts[1]) if parts[1].isdigit() else None
        path = parts[2]
        if not path and index + 1 < len(fields):
            index += 1
            path = fields[index]
            index += 1
        if path:
            results[path] = (additions, deletions)
    return results


def parse_zero_context_ranges(output: str) -> dict[str, list[tuple[int, int]]]:
    """Extract target-side line ranges from a zero-context unified diff."""
    ranges: dict[str, list[tuple[int, int]]] = {}
    path: str | None = None
    for line in output.splitlines():
        if line.startswith("+++ b/"):
            path = line[6:]
        elif line.startswith("+++ /dev/null"):
            path = None
        elif path is not None and line.startswith("@@ "):
            target = line.split(" ")[2].removeprefix("+")
            start_text, _, count_text = target.partition(",")
            start = int(start_text)
            count = int(count_text) if count_text else 1
            if count > 0:
                ranges.setdefault(path, []).append((start, start + count - 1))
    return ranges
