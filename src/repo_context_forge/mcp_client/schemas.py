"""Validation for untrusted MCP tool schemas and call arguments."""

import json
import re
from collections.abc import Mapping

from jsonschema import Draft202012Validator, SchemaError, ValidationError

from repo_context_forge.models.mcp import MCPToolDefinition

from .errors import (
    MCPConfigurationError,
    MCPProtocolError,
    MCPToolArgumentsInvalid,
    MCPToolDiscoveryFailed,
)

_TOOL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_MAX_DESCRIPTION_CHARS = 2_000


def serialized_json_chars(value: object) -> int:
    """Return deterministic serialized size or reject non-JSON-compatible input."""
    try:
        return len(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    except (TypeError, ValueError) as exc:
        raise MCPProtocolError("MCP value is not JSON-compatible") from exc


def create_tool_definition(
    *,
    server_name: str,
    namespace: str,
    name: object,
    description: object,
    input_schema: object,
    max_schema_chars: int,
) -> MCPToolDefinition:
    """Validate one SDK tool and convert it to a project-owned model."""
    if not isinstance(name, str) or not _TOOL_NAME.fullmatch(name) or "__" in name:
        raise MCPToolDiscoveryFailed(f"server {server_name} returned an invalid tool name")
    if not isinstance(description, str) or not description.strip():
        raise MCPToolDiscoveryFailed(f"tool {namespace}.{name} has no description")
    if len(description) > _MAX_DESCRIPTION_CHARS:
        raise MCPToolDiscoveryFailed(f"tool {namespace}.{name} description is too large")
    if not isinstance(input_schema, dict) or input_schema.get("type") != "object":
        raise MCPToolDiscoveryFailed(f"tool {namespace}.{name} has an invalid input schema")
    if serialized_json_chars(input_schema) > max_schema_chars:
        raise MCPToolDiscoveryFailed(f"tool {namespace}.{name} input schema is too large")
    try:
        Draft202012Validator.check_schema(input_schema)
    except SchemaError as exc:
        raise MCPToolDiscoveryFailed(f"tool {namespace}.{name} input schema is malformed") from exc
    return MCPToolDefinition(
        server_name=server_name,
        namespace=namespace,
        original_name=name,
        qualified_name=f"{namespace}.{name}",
        description=description.strip(),
        input_schema=input_schema,
    )


def validate_tool_arguments(tool: MCPToolDefinition, arguments: Mapping[str, object]) -> None:
    """Validate without coercion and expose only the failing schema path."""
    try:
        validator = Draft202012Validator(tool.input_schema)
        error = next(validator.iter_errors(dict(arguments)), None)
    except (SchemaError, ValidationError) as exc:
        raise MCPConfigurationError(
            f"tool {tool.qualified_name} schema cannot be validated"
        ) from exc
    if error is None:
        return
    path = ".".join(str(part) for part in error.absolute_path) or "arguments"
    raise MCPToolArgumentsInvalid(
        f"arguments for {tool.qualified_name} are invalid at {path}: {error.validator}"
    )
