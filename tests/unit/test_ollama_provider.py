import asyncio
import json

import httpx
import pytest

from repo_context_forge.config import LLMConfig, ModelProviderConfig
from repo_context_forge.llm.errors import (
    InvalidToolArguments,
    ModelHTTPError,
    ModelNotFound,
    ModelProviderUnavailable,
    ModelRequestTimeout,
    ModelResponseError,
)
from repo_context_forge.llm.ollama import OllamaOpenAIProvider
from repo_context_forge.models.llm import (
    ChatMessage,
    ChatRequest,
    ToolCall,
    ToolDefinition,
)


def _config(**overrides: object) -> ModelProviderConfig:
    values: dict[str, object] = {
        "provider": "ollama",
        "model": "qwen3:4b",
        "base_url": "http://ollama:11434/v1",
        "api_key": "private-key",
        "tool_calling": True,
        "temperature": 0,
        "max_output_tokens": 512,
    }
    values.update(overrides)
    return ModelProviderConfig(**values)


def _provider(
    handler: httpx.AsyncBaseTransport,
    *,
    limits: LLMConfig | None = None,
    config: ModelProviderConfig | None = None,
) -> tuple[OllamaOpenAIProvider, httpx.AsyncClient]:
    client = httpx.AsyncClient(
        base_url="http://ollama:11434/v1", transport=handler, follow_redirects=False
    )
    return (
        OllamaOpenAIProvider(
            "qwen-local", config or _config(), limits or LLMConfig(), client=client
        ),
        client,
    )


def test_normal_request_conversion_and_response_parsing() -> None:
    captured: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-1",
                "model": "qwen3:4b",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "READY"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 8,
                    "completion_tokens": 1,
                    "total_tokens": 9,
                },
            },
        )

    provider, client = _provider(httpx.MockTransport(handler))
    response = asyncio.run(
        provider.chat(
            ChatRequest(
                model="qwen-local",
                messages=[
                    ChatMessage(role="system", content="Be concise."),
                    ChatMessage(role="user", content="Ready?"),
                ],
                temperature=0.5,
                max_output_tokens=20,
            )
        )
    )
    assert captured["model"] == "qwen3:4b"
    assert captured["temperature"] == 0.5
    assert captured["max_tokens"] == 20
    assert "tools" not in captured
    assert response.message.content == "READY"
    assert response.model == "qwen3:4b"
    assert response.usage is not None and response.usage.total_tokens == 9
    asyncio.run(provider.close())
    assert client.is_closed


def test_tool_messages_definitions_and_multiple_calls() -> None:
    captured: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "one",
                                    "type": "function",
                                    "function": {
                                        "name": "lookup",
                                        "arguments": '{"name":"A"}',
                                    },
                                },
                                {
                                    "id": "two",
                                    "type": "function",
                                    "function": {
                                        "name": "lookup",
                                        "arguments": {"name": "B"},
                                    },
                                },
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            },
        )

    provider, _ = _provider(httpx.MockTransport(handler))
    response = asyncio.run(
        provider.chat(
            ChatRequest(
                model="qwen-local",
                messages=[
                    ChatMessage(
                        role="assistant",
                        tool_calls=[ToolCall(id="prior", name="lookup", arguments={"x": 1})],
                    ),
                    ChatMessage(role="tool", content="result", tool_call_id="prior"),
                ],
                tools=[
                    ToolDefinition(
                        name="lookup",
                        description="Look up one item.",
                        input_schema={"type": "object", "properties": {}},
                    )
                ],
            )
        )
    )
    assert len(response.message.tool_calls) == 2
    assert response.message.tool_calls[1].arguments == {"name": "B"}
    assert response.usage is None
    messages = captured["messages"]
    assert isinstance(messages, list)
    assert messages[1]["tool_call_id"] == "prior"
    tools = captured["tools"]
    assert isinstance(tools, list)
    assert tools[0]["function"]["name"] == "lookup"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"choices": []},
        {"choices": [{}]},
        {"choices": [{"message": {"content": None}}]},
    ],
)
def test_invalid_empty_provider_responses(payload: dict[str, object]) -> None:
    provider, _ = _provider(httpx.MockTransport(lambda _: httpx.Response(200, json=payload)))
    with pytest.raises(ModelResponseError):
        asyncio.run(
            provider.chat(
                ChatRequest(
                    model="qwen-local",
                    messages=[ChatMessage(role="user", content="private prompt")],
                )
            )
        )


def test_malformed_tool_arguments_are_typed_and_safe() -> None:
    payload = {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {
                            "id": "call",
                            "function": {"name": "lookup", "arguments": "{broken"},
                        }
                    ]
                }
            }
        ]
    }
    provider, _ = _provider(httpx.MockTransport(lambda _: httpx.Response(200, json=payload)))
    with pytest.raises(InvalidToolArguments, match="tool arguments") as error:
        asyncio.run(
            provider.chat(
                ChatRequest(
                    model="qwen-local",
                    messages=[ChatMessage(role="user", content="private prompt")],
                )
            )
        )
    assert "private prompt" not in str(error.value)
    assert "private-key" not in str(error.value)


@pytest.mark.parametrize(
    ("handler", "expected"),
    [
        (lambda _: httpx.Response(400, text="private response"), ModelHTTPError),
        (lambda _: httpx.Response(404, text="missing"), ModelNotFound),
        (lambda _: httpx.Response(500, text="private response"), ModelHTTPError),
        (lambda _: httpx.Response(200, text="not json"), ModelResponseError),
    ],
)
def test_http_and_payload_errors_are_sanitized(handler: object, expected: type[Exception]) -> None:
    provider, _ = _provider(httpx.MockTransport(handler))  # type: ignore[arg-type]
    with pytest.raises(expected) as error:
        asyncio.run(
            provider.chat(
                ChatRequest(
                    model="qwen-local",
                    messages=[ChatMessage(role="user", content="private prompt")],
                )
            )
        )
    message = str(error.value)
    assert "private prompt" not in message
    assert "private response" not in message
    assert "private-key" not in message


@pytest.mark.parametrize(
    ("exception", "expected"),
    [
        (httpx.ConnectError("failed"), ModelProviderUnavailable),
        (httpx.ReadTimeout("slow"), ModelRequestTimeout),
    ],
)
def test_network_errors_are_typed(exception: Exception, expected: type[Exception]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if isinstance(exception, httpx.RequestError):
            exception.request = request
        raise exception

    provider, _ = _provider(httpx.MockTransport(handler))
    with pytest.raises(expected):
        asyncio.run(
            provider.chat(
                ChatRequest(
                    model="qwen-local",
                    messages=[ChatMessage(role="user", content="hello")],
                )
            )
        )


def test_oversized_response_and_health_result() -> None:
    oversized, _ = _provider(
        httpx.MockTransport(lambda _: httpx.Response(200, content=b"x" * 20)),
        limits=LLMConfig(max_response_chars=10),
    )
    with pytest.raises(ModelResponseError, match="exceeds"):
        asyncio.run(
            oversized.chat(
                ChatRequest(
                    model="qwen-local",
                    messages=[ChatMessage(role="user", content="hello")],
                )
            )
        )

    healthy, _ = _provider(
        httpx.MockTransport(lambda _: httpx.Response(200, json={"data": [{"id": "qwen3:4b"}]}))
    )
    result = asyncio.run(healthy.health_check())
    assert result.reachable is True
    assert result.model_available is True
