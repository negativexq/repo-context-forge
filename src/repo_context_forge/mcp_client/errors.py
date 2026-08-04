"""Safe MCP client exception hierarchy."""

from repo_context_forge.core.exceptions import RepositoryContextForgeError


class MCPClientError(RepositoryContextForgeError):
    """Base error for local MCP client operations."""


class MCPConfigurationError(MCPClientError):
    pass


class MCPServerUnknown(MCPClientError):
    pass


class MCPServerDisabled(MCPClientError):
    pass


class MCPServerStartupFailed(MCPClientError):
    pass


class MCPServerInitializationFailed(MCPClientError):
    pass


class MCPServerUnavailable(MCPClientError):
    pass


class MCPServerTimeout(MCPClientError):
    pass


class MCPToolDiscoveryFailed(MCPClientError):
    pass


class MCPToolUnknown(MCPClientError):
    pass


class MCPToolNotAllowed(MCPClientError):
    pass


class MCPToolArgumentsInvalid(MCPClientError):
    pass


class MCPToolExecutionFailed(MCPClientError):
    pass


class MCPToolTimeout(MCPClientError):
    pass


class MCPToolResultTooLarge(MCPClientError):
    pass


class MCPProtocolError(MCPClientError):
    pass
