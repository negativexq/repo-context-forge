import pytest
from mcp.types import CallToolResult, ImageContent, TextContent

from repo_context_forge.mcp_client.errors import (
    MCPToolArgumentsInvalid,
    MCPToolDiscoveryFailed,
)
from repo_context_forge.mcp_client.result_normalizer import normalize_tool_result
from repo_context_forge.mcp_client.schemas import create_tool_definition, validate_tool_arguments


def _tool(schema: dict[str, object] | None = None):
    return create_tool_definition(
        server_name="symbols",
        namespace="symbols",
        name="find",
        description="Find a symbol.",
        input_schema=schema
        or {
            "type": "object",
            "properties": {
                "workspace": {"type": "string"},
                "options": {
                    "type": "object",
                    "properties": {"kinds": {"type": "array", "items": {"type": "string"}}},
                    "required": ["kinds"],
                    "additionalProperties": False,
                },
            },
            "required": ["workspace"],
            "additionalProperties": False,
        },
        max_schema_chars=10_000,
    )


def test_tool_schema_and_nested_arguments_are_validated_without_coercion() -> None:
    tool = _tool()
    validate_tool_arguments(tool, {"workspace": "demo", "options": {"kinds": ["class"]}})
    with pytest.raises(MCPToolArgumentsInvalid, match="required"):
        validate_tool_arguments(tool, {})
    with pytest.raises(MCPToolArgumentsInvalid, match="type"):
        validate_tool_arguments(tool, {"workspace": 3})
    with pytest.raises(MCPToolArgumentsInvalid, match="options.kinds"):
        validate_tool_arguments(tool, {"workspace": "demo", "options": {"kinds": "class"}})
    with pytest.raises(MCPToolArgumentsInvalid, match="additionalProperties"):
        validate_tool_arguments(tool, {"workspace": "demo", "extra": True})


def test_optional_arguments_and_array_schema() -> None:
    tool = _tool(
        {
            "type": "object",
            "properties": {"values": {"type": "array", "items": {"type": "integer"}}},
        }
    )
    validate_tool_arguments(tool, {})
    validate_tool_arguments(tool, {"values": [1, 2]})
    with pytest.raises(MCPToolArgumentsInvalid):
        validate_tool_arguments(tool, {"values": ["1"]})


@pytest.mark.parametrize(
    ("name", "description", "schema"),
    [
        ("", "description", {"type": "object"}),
        ("bad.name", "description", {"type": "object"}),
        ("valid", "", {"type": "object"}),
        ("valid", "description", {"type": "array"}),
        ("valid", "description", {"type": "object", "properties": "invalid"}),
    ],
)
def test_invalid_discovered_tool_is_rejected(
    name: str, description: str, schema: dict[str, object]
) -> None:
    with pytest.raises(MCPToolDiscoveryFailed):
        create_tool_definition(
            server_name="server",
            namespace="safe",
            name=name,
            description=description,
            input_schema=schema,
            max_schema_chars=100,
        )


def test_text_json_structured_error_and_empty_results_are_normalized() -> None:
    result = normalize_tool_result(
        CallToolResult(
            content=[
                TextContent(type="text", text="hello"),
                TextContent(type="text", text='{"a":1}'),
            ],
            structuredContent={"items": [1]},
            isError=True,
        ),
        qualified_name="repository.read_file",
        server_name="repository",
        duration_ms=4,
        max_chars=1_000,
    )
    assert result.is_error is True
    assert [item.type for item in result.content] == ["text", "json"]
    assert result.structured_content == {"items": [1]}

    empty = normalize_tool_result(
        CallToolResult(content=[]),
        qualified_name="repository.list_workspaces",
        server_name="repository",
        duration_ms=0,
        max_chars=100,
    )
    assert empty.content == []


def test_result_truncation_is_unicode_safe_and_images_are_not_decoded() -> None:
    result = normalize_tool_result(
        CallToolResult(
            content=[
                TextContent(type="text", text="åβçdef"),
                ImageContent(type="image", data="not-decoded", mimeType="image/png"),
            ]
        ),
        qualified_name="server.tool",
        server_name="server",
        duration_ms=1,
        max_chars=3,
    )
    assert result.content[0].text == "åβç"
    assert result.content[1].data is None
    assert result.truncated is True
