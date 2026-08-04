"""Git machine-output parser tests."""

from repo_context_forge.parsing import (
    parse_commit_records,
    parse_name_status,
    parse_numstat,
    parse_porcelain_v2,
    parse_zero_context_ranges,
)


def test_porcelain_v2_parses_staged_unstaged_untracked_and_rename() -> None:
    output = (
        "1 M. N... 100644 100644 100644 abc def staged file.py\0"
        "1 .D N... 100644 100644 000000 abc def deleted.py\0"
        "2 R. N... 100644 100644 100644 abc def R100 new name.py\0old name.py\0"
        "? untracked file.txt\0"
    )
    statuses = parse_porcelain_v2(output)
    assert {(item.relative_path, item.status, item.staged) for item in statuses} == {
        ("staged file.py", "modified", True),
        ("deleted.py", "deleted", False),
        ("new name.py", "renamed", True),
        ("untracked file.txt", "untracked", False),
    }
    assert (
        next(item for item in statuses if item.status == "renamed").original_path == "old name.py"
    )


def test_commit_name_status_and_hunk_parsers() -> None:
    commits = parse_commit_records(
        "abc\x1fa1b2c3\x1fÅsa\x1f2025-01-01T12:00:00+03:00\x1fSubject\x1fparent1 parent2\x1e"
    )
    assert commits[0].authored_at.tzinfo is not None
    assert commits[0].parent_hashes == ["parent1", "parent2"]
    changes = parse_name_status("M\0file with spaces.py\0R100\0old.py\0new.py\0")
    assert changes[1].original_path == "old.py"
    assert parse_numstat("2\t1\tapp.py\0-\t-\tbinary.bin\0") == {
        "app.py": (2, 1),
        "binary.bin": (None, None),
    }
    ranges = parse_zero_context_ranges(
        "diff --git a/app.py b/app.py\n+++ b/app.py\n@@ -2,0 +3,2 @@\n+x\n+y\n"
    )
    assert ranges == {"app.py": [(3, 4)]}
