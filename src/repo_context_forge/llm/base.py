"""Provider abstraction for future local model consumers."""

from abc import ABC, abstractmethod
from types import TracebackType

from repo_context_forge.models.llm import ChatRequest, ChatResponse, ModelHealth


class LLMProvider(ABC):
    """Asynchronous provider with explicit context-managed HTTP lifecycle."""

    async def __aenter__(self) -> "LLMProvider":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()

    @abstractmethod
    async def health_check(self) -> ModelHealth:
        """Return safe reachability and configured-model availability metadata."""

    @abstractmethod
    async def chat(self, request: ChatRequest) -> ChatResponse:
        """Send one bounded chat completion request."""

    @abstractmethod
    async def close(self) -> None:
        """Release provider-owned HTTP resources."""
