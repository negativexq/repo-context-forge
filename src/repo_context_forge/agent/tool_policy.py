"""Permission narrowing for tools exposed to one agent run."""

from repo_context_forge.models.agent import AgentRunRequest
from repo_context_forge.models.mcp import MCPToolDefinition

from .errors import AgentToolRegistryEmpty, AgentToolRejected

_DEFAULT_DENIED = {
    "context.generate_context_pack",
    "context.create_task_bundle",
}


class AgentToolPolicy:
    def filter(
        self, tools: list[MCPToolDefinition], request: AgentRunRequest
    ) -> list[MCPToolDefinition]:
        server_names = {tool.server_name for tool in tools}
        qualified_names = {tool.qualified_name for tool in tools}
        requested_servers = set(request.allowed_servers or [])
        requested_tools = set(request.allowed_tools or [])
        unknown_servers = requested_servers - server_names
        unknown_tools = requested_tools - qualified_names
        if unknown_servers:
            raise AgentToolRejected("requested MCP server is not available")
        if unknown_tools:
            raise AgentToolRejected("requested MCP tool is not available")
        selected = [
            tool
            for tool in tools
            if tool.qualified_name not in _DEFAULT_DENIED
            and (not requested_servers or tool.server_name in requested_servers)
            and (not requested_tools or tool.qualified_name in requested_tools)
        ]
        if not selected:
            raise AgentToolRegistryEmpty("no allowed MCP tools are available for the agent")
        return sorted(selected, key=lambda item: item.qualified_name)
