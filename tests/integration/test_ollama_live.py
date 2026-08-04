import asyncio
import os
from pathlib import Path

import pytest

from repo_context_forge.config import load_config
from repo_context_forge.core.factories import create_model_client, create_model_registry
from repo_context_forge.models.llm import ChatMessage, ChatRequest

pytestmark = pytest.mark.ollama_live


@pytest.mark.skipif(
    os.environ.get("RCF_RUN_OLLAMA_TESTS") != "1",
    reason="set RCF_RUN_OLLAMA_TESTS=1 to run configured live Ollama tests",
)
def test_configured_ollama_health_and_chat() -> None:
    config_path = Path("config.docker.yaml")
    if not config_path.is_file():
        pytest.fail("config.docker.yaml is required for the live Ollama test")
    config = load_config(config_path)
    registry = create_model_registry(config)
    model_name = registry.get_default_model_name()
    client = create_model_client(config)
    health = asyncio.run(client.health_check(model_name))
    assert health.reachable is True
    assert health.model_available is True
    response = asyncio.run(
        client.chat(
            ChatRequest(
                model=model_name,
                messages=[ChatMessage(role="user", content="Reply with the word READY.")],
                temperature=0,
                max_output_tokens=200,
            )
        )
    )
    assert response.message.content or response.message.tool_calls
