"""Ollama provider through its OpenAI-compatible HTTP API."""

import json
import time
from collections.abc import Callable
from typing import cast

import httpx

from repo_context_forge.config import LLMConfig, ModelProviderConfig
from repo_context_forge.models.llm import (
    ChatMessage,
    ChatRequest,
    ChatResponse,
    ModelHealth,
    ToolCall,
    UsageMetadata,
)

from .base import LLMProvider
from .errors import (
    InvalidToolArguments,
    LLMError,
    ModelConfigurationError,
    ModelHTTPError,
    ModelNotFound,
    ModelProviderUnavailable,
    ModelRequestTimeout,
    ModelResponseError,
)

JsonObject = dict[str, object]


class OllamaOpenAIProvider(LLMProvider):
    """Validate Ollama OpenAI responses without executing returned tool calls."""

    def __init__(
        self,
        configured_name: str,
        config: ModelProviderConfig,
        limits: LLMConfig,
        *,
        client: httpx.AsyncClient | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._configured_name = configured_name
        self._config = config
        self._limits = limits
        self._client = client
        self._monotonic = monotonic

    async def health_check(self) -> ModelHealth:
        started = self._monotonic()
        try:
            payload = await self._request_json("GET", "/models")
            models = payload.get("data")
            if not isinstance(models, list):
                raise ModelResponseError("provider models response is invalid")
            available = any(
                isinstance(item, dict) and item.get("id") == self._config.model for item in models
            )
            return ModelHealth(
                configured_name=self._configured_name,
                provider=self._config.provider,
                model=self._config.model,
                reachable=True,
                model_available=available,
                latency_ms=self._duration_ms(started),
                error=None if available else "configured model is not available",
            )
        except ModelNotFound:
            return self._failed_health(started, True, "configured model is not available")
        except ModelHTTPError as exc:
            return self._failed_health(started, True, str(exc))
        except LLMError as exc:
            return self._failed_health(started, False, str(exc))

    async def chat(self, request: ChatRequest) -> ChatResponse:
        self._validate_request(request)
        started = self._monotonic()
        payload = await self._request_json(
            "POST", "/chat/completions", json_body=self._request_payload(request)
        )
        return self._parse_chat_response(payload, self._duration_ms(started))

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _validate_request(self, request: ChatRequest) -> None:
        if request.model != self._configured_name:
            raise ModelConfigurationError("chat request model does not match provider")
        if len(request.messages) > self._limits.max_request_messages:
            raise ModelConfigurationError("chat request has too many messages")
        if len(request.tools) > self._limits.max_tool_definitions:
            raise ModelConfigurationError("chat request has too many tools")
        if request.tools and not self._config.tool_calling:
            raise ModelConfigurationError("selected model is not configured for tool calling")
        schema_chars = len(
            json.dumps(
                [tool.input_schema for tool in request.tools],
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        if schema_chars > self._limits.max_tool_schema_chars:
            raise ModelConfigurationError("tool schemas exceed the configured size limit")

    def _request_payload(self, request: ChatRequest) -> JsonObject:
        messages: list[JsonObject] = []
        for message in request.messages:
            converted: JsonObject = {"role": message.role, "content": message.content}
            if message.name is not None:
                converted["name"] = message.name
            if message.tool_call_id is not None:
                converted["tool_call_id"] = message.tool_call_id
            if message.tool_calls:
                converted["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(
                                call.arguments,
                                ensure_ascii=False,
                                separators=(",", ":"),
                                sort_keys=True,
                            ),
                        },
                    }
                    for call in message.tool_calls
                ]
            messages.append(converted)
        payload: JsonObject = {
            "model": self._config.model,
            "messages": messages,
            "temperature": (
                self._config.temperature if request.temperature is None else request.temperature
            ),
            "max_tokens": (
                self._config.max_output_tokens
                if request.max_output_tokens is None
                else request.max_output_tokens
            ),
        }
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.input_schema,
                    },
                }
                for tool in request.tools
            ]
        return payload

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: JsonObject | None = None,
    ) -> JsonObject:
        client = self._client_instance()
        try:
            async with client.stream(method, path, json=json_body) as response:
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > self._limits.max_response_chars:
                        raise ModelResponseError("provider response exceeds the configured limit")
                if response.status_code == 404:
                    raise ModelNotFound("configured model was not found")
                if response.status_code < 200 or response.status_code >= 300:
                    raise ModelHTTPError(
                        f"provider request failed with HTTP {response.status_code}"
                    )
        except httpx.TimeoutException as exc:
            raise ModelRequestTimeout("provider request timed out") from exc
        except httpx.RequestError as exc:
            raise ModelProviderUnavailable("model provider is unavailable") from exc
        try:
            parsed = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ModelResponseError("provider response is not valid JSON") from exc
        if not isinstance(parsed, dict):
            raise ModelResponseError("provider response must be a JSON object")
        return cast(JsonObject, parsed)

    def _client_instance(self) -> httpx.AsyncClient:
        if self._client is None:
            headers = {"Accept": "application/json"}
            if self._config.api_key is not None:
                headers["Authorization"] = f"Bearer {self._config.api_key.get_secret_value()}"
            self._client = httpx.AsyncClient(
                base_url=self._config.base_url,
                headers=headers,
                timeout=httpx.Timeout(self._config.request_timeout_seconds),
                follow_redirects=False,
            )
        return self._client

    def _parse_chat_response(self, payload: JsonObject, duration_ms: int) -> ChatResponse:
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ModelResponseError("provider response does not contain a valid choice")
        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict):
            raise ModelResponseError("provider response choice has no valid message")
        content = message.get("content")
        if content is not None and not isinstance(content, str):
            raise ModelResponseError("provider assistant content is invalid")
        tool_calls = self._parse_tool_calls(message.get("tool_calls"))
        if not content and not tool_calls:
            raise ModelResponseError("provider returned an empty assistant response")
        finish_reason = choice.get("finish_reason")
        if finish_reason is not None and not isinstance(finish_reason, str):
            finish_reason = str(finish_reason)
        response_model = payload.get("model")
        response_id = payload.get("id")
        return ChatResponse(
            model=response_model if isinstance(response_model, str) else self._config.model,
            message=ChatMessage(role="assistant", content=content, tool_calls=tool_calls),
            finish_reason=finish_reason,
            usage=self._parse_usage(payload.get("usage")),
            duration_ms=duration_ms,
            raw_response_id=response_id if isinstance(response_id, str) else None,
        )

    def _parse_tool_calls(self, raw_calls: object) -> list[ToolCall]:
        if raw_calls is None:
            return []
        if not isinstance(raw_calls, list):
            raise ModelResponseError("provider tool calls are invalid")
        calls: list[ToolCall] = []
        for item in raw_calls:
            if not isinstance(item, dict) or not isinstance(item.get("function"), dict):
                raise ModelResponseError("provider tool call is invalid")
            function = item["function"]
            identifier = item.get("id")
            name = function.get("name")
            if not isinstance(identifier, str) or not isinstance(name, str):
                raise ModelResponseError("provider tool call identity is invalid")
            arguments = function.get("arguments")
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError as exc:
                    raise InvalidToolArguments("tool arguments are not valid JSON") from exc
            if not isinstance(arguments, dict):
                raise InvalidToolArguments("tool arguments must be a JSON object")
            calls.append(ToolCall(id=identifier, name=name, arguments=arguments))
        return calls

    @staticmethod
    def _parse_usage(raw_usage: object) -> UsageMetadata | None:
        if not isinstance(raw_usage, dict):
            return None
        prompt = raw_usage.get("prompt_tokens")
        completion = raw_usage.get("completion_tokens")
        total = raw_usage.get("total_tokens")
        return UsageMetadata(
            input_tokens=prompt if isinstance(prompt, int) else None,
            output_tokens=completion if isinstance(completion, int) else None,
            total_tokens=total if isinstance(total, int) else None,
        )

    def _duration_ms(self, started: float) -> int:
        return max(0, round((self._monotonic() - started) * 1_000))

    def _failed_health(self, started: float, reachable: bool, error: str) -> ModelHealth:
        return ModelHealth(
            configured_name=self._configured_name,
            provider=self._config.provider,
            model=self._config.model,
            reachable=reachable,
            model_available=False,
            latency_ms=self._duration_ms(started),
            error=error,
        )
