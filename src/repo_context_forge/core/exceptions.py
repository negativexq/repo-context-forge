"""Domain exceptions for secure repository operations."""


class RepositoryContextForgeError(Exception):
    """Base class for expected repository-context errors."""


class WorkspaceNotFound(RepositoryContextForgeError):
    """The requested workspace is not registered."""


class WorkspaceAlreadyExists(RepositoryContextForgeError):
    """A workspace name is already registered."""


class InvalidWorkspaceName(RepositoryContextForgeError):
    """A workspace name does not meet the registry naming policy."""


class InvalidWorkspaceRoot(RepositoryContextForgeError):
    """A workspace root is missing or is not a directory."""


class InvalidRepositoryPath(RepositoryContextForgeError):
    """A repository-relative path is malformed or escapes its workspace."""


class RepositoryPathNotFound(RepositoryContextForgeError):
    """A requested repository path does not exist."""


class RepositoryAccessDenied(RepositoryContextForgeError):
    """A repository path is denied by the security policy."""


class RepositoryFileTooLarge(RepositoryContextForgeError):
    """A file exceeds the configured read-size limit."""


class BinaryFileNotSupported(RepositoryContextForgeError):
    """A repository file is not supported UTF-8 text."""


class InvalidLineRange(RepositoryContextForgeError):
    """A requested line range is invalid."""


class RepositoryTreeLimitExceeded(RepositoryContextForgeError):
    """A repository operation received a non-positive tree limit."""


class InvalidRepositoryLimit(RepositoryContextForgeError):
    """A repository operation received a non-positive limit."""


class InvalidSearchQuery(RepositoryContextForgeError):
    """A lexical search query is empty or invalid."""


class InvalidSearchPattern(RepositoryContextForgeError):
    """A regular expression cannot be compiled safely."""


class SearchPatternTooLong(RepositoryContextForgeError):
    """A regular expression exceeds the bounded pattern length."""


class InvalidSearchLimit(RepositoryContextForgeError):
    """A search operation received a non-positive limit."""


class PythonSymbolNotFound(RepositoryContextForgeError):
    """A requested qualified Python symbol was not found."""


class AmbiguousPythonSymbol(RepositoryContextForgeError):
    """A Python symbol lookup matched more than one definition."""


class PythonSourceParseError(RepositoryContextForgeError):
    """A selected Python source file cannot be parsed."""


class UnsupportedSymbolFile(RepositoryContextForgeError):
    """A selected file is not supported for Python symbol analysis."""


class DependencyParseError(RepositoryContextForgeError):
    """A dependency declaration cannot be parsed safely."""


class DependencyNotFound(RepositoryContextForgeError):
    """A requested internal module or dependency was not found."""


class GitNotAvailable(RepositoryContextForgeError):
    """The Git executable is unavailable."""


class NotAGitRepository(RepositoryContextForgeError):
    """The selected workspace root is not a Git repository top level."""


class InvalidGitRevision(RepositoryContextForgeError):
    """A Git revision is malformed or cannot be resolved."""


class GitCommandFailed(RepositoryContextForgeError):
    """An allowlisted read-only Git operation failed."""


class GitOperationNotAllowed(RepositoryContextForgeError):
    """A Git operation is outside the read-only allowlist."""


class GitResultLimitExceeded(RepositoryContextForgeError):
    """A Git operation received an invalid result bound."""


class ContextOutputError(RepositoryContextForgeError):
    """A context output path or write operation is unsafe."""


class ContextPackNotFound(RepositoryContextForgeError):
    """A context pack or artifact does not exist."""


class ContextPackConflict(RepositoryContextForgeError):
    """An existing context pack belongs to another workspace."""


class ContextPackValidationError(RepositoryContextForgeError):
    """A generated context pack failed integrity validation."""


class InvalidContextArtifact(RepositoryContextForgeError):
    """A context artifact name is not in the generated allowlist."""


class InvalidTaskBundle(RepositoryContextForgeError):
    """A task bundle request or name is invalid."""
