"""Lifecycle orchestration for one-shot local model operations."""

from repo_context_forge.core.model_registry import ModelRegistry
from repo_context_forge.models.llm import ChatRequest, ChatResponse, ModelHealth


class ModelClient:
    """Create and close one provider for each explicit operation."""

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    async def health_check(self, model_name: str | None = None) -> ModelHealth:
        selected = model_name or self._registry.get_default_model_name()
        provider = self._registry.create_provider(selected)
        async with provider:
            return await provider.health_check()

    async def chat(self, request: ChatRequest) -> ChatResponse:
        provider = self._registry.create_provider(request.model)
        async with provider:
            return await provider.chat(request)
