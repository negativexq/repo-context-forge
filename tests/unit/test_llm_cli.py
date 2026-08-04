from typing import cast

from typer.testing import CliRunner

from repo_context_forge.cli import main as cli
from repo_context_forge.llm.errors import InvalidToolArguments
from repo_context_forge.models.llm import (
    ChatMessage,
    ChatResponse,
    ModelHealth,
    ModelSummary,
    ToolCall,
)

runner = CliRunner()


class FakeRegistry:
    def list_models(self) -> list[ModelSummary]:
        return [
            ModelSummary(
                name="qwen-local",
                provider="ollama",
                model="qwen3:4b",
                enabled=True,
                tool_calling=True,
                base_url="http://ollama:11434/v1",
            )
        ]

    def get_default_model_name(self) -> str:
        return "qwen-local"


class FakeClient:
    def __init__(
        self,
        *,
        health: ModelHealth | None = None,
        response: ChatResponse | None = None,
        error: Exception | None = None,
    ) -> None:
        self.health = health
        self.response = response
        self.error = error

    async def health_check(self, model_name: str | None = None) -> ModelHealth:
        if self.error:
            raise self.error
        return cast(ModelHealth, self.health)

    async def chat(self, request: object) -> ChatResponse:
        if self.error:
            raise self.error
        return cast(ChatResponse, self.response)


def _patch(monkeypatch: object, registry: FakeRegistry, client: FakeClient) -> None:
    monkeypatch.setattr(cli, "_model_registry", lambda _: registry)  # type: ignore[attr-defined]
    monkeypatch.setattr(cli, "_model_client", lambda _: client)  # type: ignore[attr-defined]


def test_models_list_and_missing_configuration(monkeypatch: object) -> None:
    missing = runner.invoke(cli.app, ["models", "health"])
    assert missing.exit_code != 0
    assert "no default model" in missing.output

    _patch(monkeypatch, FakeRegistry(), FakeClient())
    result = runner.invoke(cli.app, ["models", "list"])
    assert result.exit_code == 0
    assert "qwen-local" in result.stdout
    assert "api_key" not in result.stdout


def test_models_health_success_and_failure(monkeypatch: object) -> None:
    healthy = ModelHealth(
        configured_name="qwen-local",
        provider="ollama",
        model="qwen3:4b",
        reachable=True,
        model_available=True,
        latency_ms=5,
    )
    _patch(monkeypatch, FakeRegistry(), FakeClient(health=healthy))
    result = runner.invoke(cli.app, ["models", "health", "qwen-local"])
    assert result.exit_code == 0
    assert "model_available: true" in result.stdout

    failed = healthy.model_copy(
        update={"reachable": False, "model_available": False, "error": "unavailable"}
    )
    _patch(monkeypatch, FakeRegistry(), FakeClient(health=failed))
    result = runner.invoke(cli.app, ["models", "health", "qwen-local"])
    assert result.exit_code != 0
    assert "unavailable" in result.output


def test_models_chat_text_and_tool_call(monkeypatch: object) -> None:
    text_response = ChatResponse(
        model="qwen3:4b",
        message=ChatMessage(role="assistant", content="READY"),
        duration_ms=1,
    )
    _patch(monkeypatch, FakeRegistry(), FakeClient(response=text_response))
    result = runner.invoke(cli.app, ["models", "chat", "qwen-local", "Reply with READY"])
    assert result.exit_code == 0
    assert result.stdout.strip() == "READY"

    tool_response = ChatResponse(
        model="qwen3:4b",
        message=ChatMessage(
            role="assistant",
            tool_calls=[ToolCall(id="call", name="lookup", arguments={"name": "A"})],
        ),
        duration_ms=1,
    )
    _patch(monkeypatch, FakeRegistry(), FakeClient(response=tool_response))
    result = runner.invoke(cli.app, ["models", "chat", "qwen-local", "Use a tool"])
    assert result.exit_code == 0
    assert "Tool call: lookup" in result.stdout
    assert '"name": "A"' in result.stdout


def test_models_tool_test_success_and_validation_failures(monkeypatch: object) -> None:
    valid = ChatResponse(
        model="qwen3:4b",
        message=ChatMessage(
            role="assistant",
            tool_calls=[
                ToolCall(
                    id="call",
                    name="find_symbol_definitions",
                    arguments={"workspace": "demo", "name": "RepositoryService"},
                )
            ],
        ),
        duration_ms=1,
    )
    _patch(monkeypatch, FakeRegistry(), FakeClient(response=valid))
    result = runner.invoke(cli.app, ["models", "tool-test", "qwen-local"])
    assert result.exit_code == 0
    assert "find_symbol_definitions" in result.stdout

    no_call = valid.model_copy(update={"message": ChatMessage(role="assistant", content="No tool")})
    _patch(monkeypatch, FakeRegistry(), FakeClient(response=no_call))
    assert runner.invoke(cli.app, ["models", "tool-test"]).exit_code != 0

    wrong = valid.model_copy(
        update={
            "message": ChatMessage(
                role="assistant",
                tool_calls=[ToolCall(id="call", name="wrong", arguments={})],
            )
        }
    )
    _patch(monkeypatch, FakeRegistry(), FakeClient(response=wrong))
    assert runner.invoke(cli.app, ["models", "tool-test"]).exit_code != 0

    _patch(
        monkeypatch,
        FakeRegistry(),
        FakeClient(error=InvalidToolArguments("tool arguments are invalid")),
    )
    malformed = runner.invoke(cli.app, ["models", "tool-test"])
    assert malformed.exit_code != 0
    assert "tool arguments are invalid" in malformed.output
