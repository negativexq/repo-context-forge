import asyncio

import pytest

from repo_context_forge.config import LLMConfig, ModelProviderConfig, ModelsConfig
from repo_context_forge.core.model_registry import ModelRegistry
from repo_context_forge.llm.base import LLMProvider
from repo_context_forge.llm.client import ModelClient
from repo_context_forge.llm.errors import (
    ModelConfigurationError,
    ModelDisabled,
    UnknownModel,
)
from repo_context_forge.models.llm import ChatRequest, ChatResponse, ModelHealth


class FakeProvider(LLMProvider):
    def __init__(self) -> None:
        self.closed = False

    async def health_check(self) -> ModelHealth:
        return ModelHealth(
            configured_name="alpha",
            provider="ollama",
            model="demo",
            reachable=True,
            model_available=True,
        )

    async def chat(self, request: ChatRequest) -> ChatResponse:
        raise AssertionError("chat was not expected")

    async def close(self) -> None:
        self.closed = True


def _config(*, enabled: bool = True) -> ModelProviderConfig:
    return ModelProviderConfig(
        provider="ollama",
        model="demo",
        base_url="http://localhost:11434/v1",
        enabled=enabled,
    )


def test_registry_listing_selection_and_construction_are_network_free() -> None:
    created: list[FakeProvider] = []

    def factory(name: str, config: ModelProviderConfig, limits: LLMConfig) -> LLMProvider:
        assert (name, config.model, limits.max_request_messages) == ("alpha", "demo", 100)
        provider = FakeProvider()
        created.append(provider)
        return provider

    registry = ModelRegistry(
        ModelsConfig(
            default="alpha",
            providers={"zeta": _config(), "alpha": _config()},
        ),
        LLMConfig(),
        {"ollama": factory},
    )
    assert [item.name for item in registry.list_models()] == ["alpha", "zeta"]
    assert registry.get_default_model_name() == "alpha"
    assert registry.get_model_config("zeta").model == "demo"
    assert created == []
    provider = registry.create_provider("alpha")
    assert provider is created[0]


def test_registry_rejects_unknown_disabled_and_unsupported_models() -> None:
    registry = ModelRegistry(
        ModelsConfig(providers={"disabled": _config(enabled=False)}), LLMConfig()
    )
    with pytest.raises(UnknownModel):
        registry.create_provider("missing")
    with pytest.raises(ModelDisabled):
        registry.create_provider("disabled")
    with pytest.raises(ModelConfigurationError):
        registry.get_default_model_name()

    unsupported = _config().model_copy(update={"provider": "unsupported"})
    constructed = ModelsConfig.model_construct(default=None, providers={"other": unsupported})
    with pytest.raises(ModelConfigurationError):
        ModelRegistry(constructed, LLMConfig()).create_provider("other")


def test_model_client_closes_provider_after_operation() -> None:
    provider = FakeProvider()
    registry = ModelRegistry(
        ModelsConfig(default="alpha", providers={"alpha": _config()}),
        LLMConfig(),
        {"ollama": lambda *_: provider},
    )
    health = asyncio.run(ModelClient(registry).health_check())
    assert health.reachable is True
    assert provider.closed is True
