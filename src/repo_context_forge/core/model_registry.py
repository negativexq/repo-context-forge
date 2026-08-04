"""Network-free registry for named local model provider configurations."""

from collections.abc import Callable, Mapping

from repo_context_forge.config import LLMConfig, ModelProviderConfig, ModelsConfig
from repo_context_forge.llm.base import LLMProvider
from repo_context_forge.llm.errors import (
    ModelConfigurationError,
    ModelDisabled,
    UnknownModel,
)
from repo_context_forge.llm.ollama import OllamaOpenAIProvider
from repo_context_forge.models.llm import ModelSummary

ProviderFactory = Callable[[str, ModelProviderConfig, LLMConfig], LLMProvider]


def _create_ollama_provider(
    name: str, config: ModelProviderConfig, limits: LLMConfig
) -> LLMProvider:
    return OllamaOpenAIProvider(name, config, limits)


class ModelRegistry:
    """Select configurations and create fresh providers without network access."""

    def __init__(
        self,
        models: ModelsConfig,
        limits: LLMConfig,
        provider_factories: Mapping[str, ProviderFactory] | None = None,
    ) -> None:
        self._models = models
        self._limits = limits
        self._provider_factories = dict(provider_factories or {"ollama": _create_ollama_provider})

    def list_models(self) -> list[ModelSummary]:
        return [
            ModelSummary(
                name=name,
                provider=config.provider,
                model=config.model,
                enabled=config.enabled,
                tool_calling=config.tool_calling,
                base_url=config.base_url,
            )
            for name, config in sorted(self._models.providers.items())
        ]

    def get_model_config(self, name: str) -> ModelProviderConfig:
        try:
            return self._models.providers[name]
        except KeyError as exc:
            raise UnknownModel("configured model was not found") from exc

    def get_default_model_name(self) -> str:
        if self._models.default is None:
            raise ModelConfigurationError("no default model is configured")
        config = self.get_model_config(self._models.default)
        if not config.enabled:
            raise ModelDisabled("default model is disabled")
        return self._models.default

    def create_provider(self, name: str) -> LLMProvider:
        config = self.get_model_config(name)
        if not config.enabled:
            raise ModelDisabled("selected model is disabled")
        factory = self._provider_factories.get(config.provider)
        if factory is None:
            raise ModelConfigurationError("model provider type is not supported")
        return factory(name, config, self._limits)
