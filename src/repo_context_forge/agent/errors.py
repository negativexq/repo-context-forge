"""Safe exceptions for the local read-only agent runtime."""

from repo_context_forge.core.exceptions import RepositoryContextForgeError


class AgentError(RepositoryContextForgeError):
    pass


class AgentConfigurationError(AgentError):
    pass


class AgentInputTooLarge(AgentError):
    pass


class AgentModelUnavailable(AgentError):
    pass


class AgentToolRegistryEmpty(AgentError):
    pass


class AgentIterationLimitReached(AgentError):
    pass


class AgentToolCallLimitReached(AgentError):
    pass


class AgentDuplicateToolLoop(AgentError):
    pass


class AgentUnknownTool(AgentError):
    pass


class AgentToolRejected(AgentError):
    pass


class AgentToolExecutionError(AgentError):
    pass


class AgentNoFinalAnswer(AgentError):
    pass


class AgentGroundingError(AgentError):
    pass


class AgentAnswerTooLarge(AgentError):
    pass
