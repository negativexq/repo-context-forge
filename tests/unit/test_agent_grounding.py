from repo_context_forge.agent.grounding import GroundingValidator
from repo_context_forge.agent.source_extraction import SourceExtractor
from repo_context_forge.models.agent import AgentSourceReference
from repo_context_forge.models.mcp import MCPContentItem, MCPToolResult


def _result(structured: object = None, text: str | None = None) -> MCPToolResult:
    return MCPToolResult(
        qualified_name="symbols.find_symbol_definitions",
        server_name="symbols",
        is_error=False,
        content=[MCPContentItem(type="text", text=text)] if text else [],
        structured_content=structured,
        duration_ms=1,
        truncated=False,
        raw_content_chars=10,
    )


def test_source_extractor_handles_structured_shapes_and_deduplicates() -> None:
    sources = SourceExtractor().extract(
        _result(
            {
                "symbols": [
                    {
                        "location": {
                            "relative_path": "src/demo.py",
                            "start_line": 4,
                            "end_line": 14,
                        }
                    },
                    {"relative_path": "src/demo.py", "start_line": 4, "end_line": 14},
                    {"relative_path": "/private/file.py", "line_number": 1},
                    {"relative_path": "../escape.py", "line_number": 1},
                ]
            }
        )
    )
    assert [(item.relative_path, item.start_line, item.end_line) for item in sources] == [
        ("src/demo.py", 4, 14)
    ]
    assert sources[0].source_type == "symbol"


def test_source_extractor_uses_only_strict_text_fallback() -> None:
    sources = SourceExtractor().extract(
        _result(text="Mention src/no.py:3\nSource: tests/test_demo.py:7-9")
    )
    assert [source.relative_path for source in sources] == ["tests/test_demo.py"]


def test_grounding_accepts_observed_and_flags_unseen_citations() -> None:
    observed = [
        AgentSourceReference(
            relative_path="src/demo.py",
            start_line=4,
            end_line=14,
            source_type="symbol",
            tool_name="symbols.find",
        )
    ]
    answer, sources, warnings, unsupported = GroundingValidator().validate(
        "Defined here. Source: src/demo.py:5-10\nBad: Source: src/missing.py:1",
        observed,
        require_sources=True,
    )
    assert answer.startswith("Defined here")
    assert sources == observed
    assert warnings
    assert unsupported[0].claim == "Source: src/missing.py:1"


def test_grounding_appends_only_observed_sources() -> None:
    observed = [
        AgentSourceReference(
            relative_path="src/demo.py",
            start_line=4,
            end_line=14,
            source_type="symbol",
            tool_name="symbols.find",
        )
    ]
    answer, sources, warnings, unsupported = GroundingValidator().validate(
        "The class is defined in the repository.", observed, require_sources=True
    )
    assert "Sources used:" in answer
    assert "Source: src/demo.py:4-14" in answer
    assert sources == observed
    assert warnings and not unsupported


def test_grounding_flags_absolute_citation() -> None:
    _, sources, warnings, unsupported = GroundingValidator().validate(
        "Source: /private/project/file.py:10", [], require_sources=True
    )
    assert sources == []
    assert warnings
    assert unsupported[0].reason == "absolute source citations are not allowed"


def test_grounding_does_not_accept_invalid_line_suffix_as_file_citation() -> None:
    observed = [
        AgentSourceReference(
            relative_path="src/demo.py",
            source_type="file",
            tool_name="repository.get_file_metadata",
        )
    ]
    _, sources, _, _ = GroundingValidator().validate(
        "Source: src/demo.py:0", observed, require_sources=False
    )
    assert sources == []
