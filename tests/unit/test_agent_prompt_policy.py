import pytest

from repo_context_forge.agent.errors import AgentToolRegistryEmpty, AgentToolRejected
from repo_context_forge.agent.prompt_builder import AgentPromptBuilder
from repo_context_forge.agent.tool_policy import AgentToolPolicy
from repo_context_forge.models.agent import AgentRunRequest
from repo_context_forge.models.mcp import MCPToolDefinition


def _tool(name: str, server: str | None = None) -> MCPToolDefinition:
    namespace, original = name.split(".")
    return MCPToolDefinition(
        server_name=server or namespace,
        namespace=namespace,
        original_name=original,
        qualified_name=name,
        description="Safe tool.",
        input_schema={"type": "object"},
    )


def test_prompt_is_bounded_grounded_and_read_only() -> None:
    prompt = AgentPromptBuilder().build("demo")
    assert "workspace `demo`" in prompt
    assert "read-only" in prompt
    assert "Source: path/to/file.py:10-35" in prompt
    assert "Inference:" in prompt
    assert "/Users/" not in prompt
    assert len(prompt) < 3_000


def test_policy_defaults_exclude_context_writes_and_sorts() -> None:
    tools = [
        _tool("symbols.find"),
        _tool("context.create_task_bundle"),
        _tool("repository.read_file"),
        _tool("context.generate_context_pack"),
        _tool("context.inspect_context_manifest"),
    ]
    selected = AgentToolPolicy().filter(tools, AgentRunRequest(workspace="demo", question="Q"))
    assert [tool.qualified_name for tool in selected] == [
        "context.inspect_context_manifest",
        "repository.read_file",
        "symbols.find",
    ]


def test_policy_only_narrows_and_rejects_unknown_filters() -> None:
    tools = [_tool("repository.read_file"), _tool("symbols.find")]
    policy = AgentToolPolicy()
    selected = policy.filter(
        tools,
        AgentRunRequest(
            workspace="demo",
            question="Q",
            allowed_servers=["symbols"],
            allowed_tools=["symbols.find"],
        ),
    )
    assert [tool.qualified_name for tool in selected] == ["symbols.find"]
    with pytest.raises(AgentToolRejected):
        policy.filter(
            tools, AgentRunRequest(workspace="demo", question="Q", allowed_servers=["git"])
        )
    with pytest.raises(AgentToolRejected):
        policy.filter(
            tools, AgentRunRequest(workspace="demo", question="Q", allowed_tools=["git.status"])
        )
    with pytest.raises(AgentToolRegistryEmpty):
        policy.filter(
            [_tool("context.generate_context_pack")],
            AgentRunRequest(workspace="demo", question="Q"),
        )


def test_request_rejects_unqualified_or_unsafe_permission_filters() -> None:
    with pytest.raises(ValueError):
        AgentRunRequest(workspace="demo", question="Q", allowed_tools=["unqualified"])
    with pytest.raises(ValueError):
        AgentRunRequest(workspace="demo", question="Q", allowed_servers=["../server"])
