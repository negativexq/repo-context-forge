import asyncio
import os
from pathlib import Path

import pytest

from repo_context_forge.config import load_config
from repo_context_forge.core.factories import create_agent_runtime
from repo_context_forge.models.agent import AgentRunRequest

pytestmark = pytest.mark.ollama_agent_live


@pytest.mark.skipif(
    os.getenv("RCF_RUN_OLLAMA_AGENT_TESTS") != "1",
    reason="set RCF_RUN_OLLAMA_AGENT_TESTS=1 to run the live local agent test",
)
def test_live_ollama_agent_uses_tools_and_returns_sources() -> None:
    config_path = Path(os.getenv("RCF_OLLAMA_AGENT_CONFIG", "config.docker.yaml"))
    workspace = os.getenv("RCF_OLLAMA_AGENT_WORKSPACE", "demo")
    runtime = create_agent_runtime(load_config(config_path))
    answer = asyncio.run(
        runtime.run(
            AgentRunRequest(
                workspace=workspace,
                question="Where is WidgetRepository defined, and what methods does it contain?",
            )
        )
    )
    assert answer.tool_calls
    assert answer.sources
    assert all(not source.relative_path.startswith("/") for source in answer.sources)
