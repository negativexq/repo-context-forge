"""Bounded conversion of SDK MCP results into project-owned models."""

import json
from typing import cast

from mcp.types import CallToolResult

from repo_context_forge.models.mcp import MCPContentItem, MCPToolResult


def normalize_tool_result(
    result: CallToolResult,
    *,
    qualified_name: str,
    server_name: str,
    duration_ms: int,
    max_chars: int,
) -> MCPToolResult:
    """Normalize content without fetching resources or decoding binary media."""
    raw_dump = result.model_dump(mode="json", by_alias=True)
    raw_chars = _json_chars(raw_dump)
    remaining = max_chars
    truncated = raw_chars > max_chars
    items: list[MCPContentItem] = []
    for content in result.content:
        item, item_chars, item_truncated = _normalize_item(content, remaining)
        items.append(item)
        remaining = max(0, remaining - item_chars)
        truncated = truncated or item_truncated
    structured: object | None = result.structuredContent
    if structured is not None:
        structured_chars = _json_chars(structured)
        if structured_chars > remaining:
            structured = None
            truncated = True
        else:
            remaining -= structured_chars
    return MCPToolResult(
        qualified_name=qualified_name,
        server_name=server_name,
        is_error=result.isError,
        content=items,
        structured_content=structured,
        duration_ms=duration_ms,
        truncated=truncated,
        raw_content_chars=raw_chars,
    )


def _normalize_item(content: object, remaining: int) -> tuple[MCPContentItem, int, bool]:
    dumped = _model_dump(content)
    content_type = dumped.get("type")
    if content_type == "text":
        text = dumped.get("text")
        safe_text = text if isinstance(text, str) else ""
        bounded = safe_text[:remaining]
        try:
            parsed = json.loads(bounded)
        except (json.JSONDecodeError, TypeError):
            return (
                MCPContentItem(type="text", text=bounded),
                len(bounded),
                len(bounded) < len(safe_text),
            )
        if isinstance(parsed, (dict, list)) and len(bounded) == len(safe_text):
            return MCPContentItem(type="json", data=parsed), len(bounded), False
        return (
            MCPContentItem(type="text", text=bounded),
            len(bounded),
            len(bounded) < len(safe_text),
        )
    if content_type == "image":
        mime = dumped.get("mimeType")
        metadata: dict[str, object] = {"encoded_chars": len(str(dumped.get("data", "")))}
        metadata_chars = _json_chars(metadata)
        chars = min(metadata_chars, remaining)
        return (
            MCPContentItem(
                type="image",
                data=metadata if metadata_chars <= remaining else None,
                mime_type=mime if isinstance(mime, str) else None,
            ),
            chars,
            metadata_chars > remaining,
        )
    if content_type in {"resource", "resource_link"}:
        metadata = _resource_metadata(dumped)
        chars = _json_chars(metadata)
        return (
            MCPContentItem(type="resource", data=metadata if chars <= remaining else None),
            min(chars, remaining),
            chars > remaining,
        )
    metadata = {"content_type": str(content_type or "unknown")[:100]}
    chars = _json_chars(metadata)
    return (
        MCPContentItem(type="unknown", data=metadata if chars <= remaining else None),
        min(chars, remaining),
        chars > remaining,
    )


def _resource_metadata(dumped: dict[str, object]) -> dict[str, object]:
    resource = dumped.get("resource")
    source = cast(dict[str, object], resource) if isinstance(resource, dict) else dumped
    metadata: dict[str, object] = {}
    for source_key, target_key in (("uri", "uri"), ("name", "name"), ("mimeType", "mime_type")):
        value = source.get(source_key)
        if isinstance(value, str):
            metadata[target_key] = value[:1_000]
    return metadata


def _model_dump(value: object) -> dict[str, object]:
    method = getattr(value, "model_dump", None)
    if callable(method):
        dumped = method(mode="json", by_alias=True)
        if isinstance(dumped, dict):
            return cast(dict[str, object], dumped)
    return {"type": "unknown"}


def _json_chars(value: object) -> int:
    try:
        return len(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    except (TypeError, ValueError):
        return 0
