import pytest
from pydantic import ValidationError

from repo_context_forge.config import MCPConfig, Settings


def _server(**updates: object) -> dict[str, object]:
    data: dict[str, object] = {
        "transport": "stdio",
        "command": "uv",
        "args": ["run", "rcf-mcp-repository"],
        "namespace": "repository",
        "allowed_tools": ["*"],
    }
    data.update(updates)
    return data


def test_mcp_configuration_is_optional_and_validated() -> None:
    assert Settings().mcp.servers == {}
    config = MCPConfig.model_validate({"servers": {"repository": _server()}})
    assert config.servers["repository"].args[0] == "run"


@pytest.mark.parametrize(
    "payload",
    [
        {"servers": {"repository": _server(command="")}},
        {"servers": {"repository": _server(transport="sse")}},
        {"servers": {"repository": _server(namespace="bad.name")}},
        {"servers": {"../bad": _server()}},
        {"startup_timeout_seconds": 0},
        {"max_tool_result_chars": -1},
    ],
)
def test_invalid_mcp_configuration_is_rejected(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        MCPConfig.model_validate(payload)


def test_duplicate_namespace_and_invalid_allowlist_are_rejected() -> None:
    with pytest.raises(ValidationError, match="unique"):
        MCPConfig.model_validate(
            {
                "servers": {
                    "first": _server(),
                    "second": _server(namespace="repository"),
                }
            }
        )
    with pytest.raises(ValidationError, match="allowed_tools"):
        MCPConfig.model_validate({"servers": {"repository": _server(allowed_tools=["bad.tool"])}})


def test_disabled_server_and_explicit_environment_are_preserved() -> None:
    config = MCPConfig.model_validate(
        {"servers": {"repository": _server(enabled=False, env={"RCF_MODE": "test"})}}
    )
    assert config.servers["repository"].enabled is False
    assert config.servers["repository"].env == {"RCF_MODE": "test"}


def test_conservative_allowed_tool_globs_are_supported() -> None:
    config = MCPConfig.model_validate(
        {"servers": {"repository": _server(allowed_tools=["read_*", "list_?"])}}
    )
    assert config.servers["repository"].allowed_tools == ["read_*", "list_?"]
