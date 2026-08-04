from pathlib import Path

import pytest
from pydantic import ValidationError

from repo_context_forge.config import (
    LLMConfig,
    ModelProviderConfig,
    ModelsConfig,
    load_config,
)


def _provider(**overrides: object) -> ModelProviderConfig:
    values: dict[str, object] = {
        "provider": "ollama",
        "model": "qwen3:4b",
        "base_url": "http://127.0.0.1:11434/v1/",
        "api_key": "not-public",
        "tool_calling": True,
    }
    values.update(overrides)
    return ModelProviderConfig(**values)


def test_model_configuration_is_optional_and_network_free() -> None:
    settings = load_config(None)
    assert settings.models.providers == {}
    assert settings.models.default is None
    assert settings.llm == LLMConfig()


def test_valid_default_model_and_api_key_redaction() -> None:
    provider = _provider()
    models = ModelsConfig(default="qwen-local", providers={"qwen-local": provider})
    assert provider.base_url == "http://127.0.0.1:11434/v1"
    assert models.default == "qwen-local"
    serialized = provider.model_dump(mode="json")
    assert "api_key" not in serialized
    assert "not-public" not in repr(provider)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("provider", "cloud"),
        ("base_url", "file:///tmp/ollama"),
        ("base_url", "http://user:pass@localhost:11434/v1"),
        ("request_timeout_seconds", 0),
        ("context_window", 0),
        ("temperature", 2.1),
    ],
)
def test_invalid_model_provider_values(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        _provider(**{field: value})


def test_invalid_model_names_and_defaults() -> None:
    provider = _provider()
    with pytest.raises(ValidationError):
        ModelsConfig(providers={"bad name": provider})
    with pytest.raises(ValidationError):
        ModelsConfig(default="missing", providers={"configured": provider})
    with pytest.raises(ValidationError):
        ModelsConfig(
            default="disabled",
            providers={"disabled": provider.model_copy(update={"enabled": False})},
        )


def test_yaml_model_configuration_loads_without_contacting_provider(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text(
        """
models:
  default: qwen-local
  providers:
    qwen-local:
      provider: ollama
      model: qwen3:4b
      base_url: http://ollama:11434/v1
llm:
  max_response_chars: 1234
""",
        encoding="utf-8",
    )
    settings = load_config(config)
    assert settings.models.providers["qwen-local"].model == "qwen3:4b"
    assert settings.llm.max_response_chars == 1_234
