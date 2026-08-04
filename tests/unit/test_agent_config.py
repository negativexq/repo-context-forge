import pytest
from pydantic import ValidationError

from repo_context_forge.config import AgentConfig, Settings


def test_agent_config_defaults_and_valid_values() -> None:
    assert Settings().agent.max_tool_iterations == 8
    config = AgentConfig(default_model="qwen-local", max_tool_iterations=3)
    assert config.default_model == "qwen-local"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_tool_iterations", 0),
        ("max_total_tool_calls", 0),
        ("max_tool_result_chars", 0),
        ("duplicate_tool_call_limit", 0),
        ("allow_parallel_tool_calls", True),
    ],
)
def test_agent_config_rejects_invalid_limits(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        AgentConfig(**{field: value})


def test_agent_config_validates_related_bounds() -> None:
    with pytest.raises(ValidationError, match="per-iteration"):
        AgentConfig(max_tool_calls_per_iteration=5, max_total_tool_calls=4)
    with pytest.raises(ValidationError, match="cumulative"):
        AgentConfig(max_tool_result_chars=200, max_total_tool_result_chars=100)
