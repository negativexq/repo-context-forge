"""Safe project-owned errors for local model providers."""

from repo_context_forge.core.exceptions import RepositoryContextForgeError


class LLMError(RepositoryContextForgeError):
    """Base class for expected local model failures."""


class ModelConfigurationError(LLMError):
    """Model configuration is missing or internally inconsistent."""


class ModelNotFound(LLMError):
    """The provider does not have the configured underlying model."""


class ModelProviderUnavailable(LLMError):
    """The configured provider cannot be reached."""


class ModelRequestTimeout(LLMError):
    """The provider request exceeded its configured timeout."""


class ModelHTTPError(LLMError):
    """The provider returned an unsuccessful HTTP status."""


class ModelResponseError(LLMError):
    """The provider returned an invalid or oversized response."""


class InvalidToolArguments(ModelResponseError):
    """A provider tool call did not contain a JSON object as arguments."""


class ModelDisabled(LLMError):
    """The selected model is disabled."""


class UnknownModel(LLMError):
    """The selected configured model does not exist."""
