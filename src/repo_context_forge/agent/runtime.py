"""Bounded sequential LLM-to-MCP tool loop for one read-only workspace."""

import asyncio
import json
import time
from collections.abc import Callable

from repo_context_forge.config import AgentConfig, LLMConfig
from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.core.model_registry import ModelRegistry
from repo_context_forge.core.tool_registry import ToolRegistry
from repo_context_forge.llm.base import LLMProvider
from repo_context_forge.llm.errors import ModelConfigurationError
from repo_context_forge.mcp_client.errors import MCPClientError, MCPToolTimeout
from repo_context_forge.mcp_client.manager import MCPClientManager
from repo_context_forge.mcp_client.schemas import validate_tool_arguments
from repo_context_forge.models.agent import (
    AgentAnswer,
    AgentIteration,
    AgentRunRequest,
    AgentRunTrace,
    AgentSourceReference,
    AgentToolCall,
    AgentToolStatus,
)
from repo_context_forge.models.llm import ChatMessage, ChatRequest, ToolCall
from repo_context_forge.models.mcp import MCPToolCallRequest, MCPToolDefinition, MCPToolResult

from .errors import (
    AgentAnswerTooLarge,
    AgentDuplicateToolLoop,
    AgentInputTooLarge,
    AgentIterationLimitReached,
    AgentNoFinalAnswer,
    AgentToolCallLimitReached,
    AgentToolRejected,
    AgentUnknownTool,
)
from .grounding import GroundingValidator
from .prompt_builder import AgentPromptBuilder
from .source_extraction import SourceExtractor
from .tool_policy import AgentToolPolicy

ManagerFactory = Callable[[], MCPClientManager]
ProviderFactory = Callable[[str], LLMProvider]


class AgentRuntime:
    """Coordinate one stateless model session and local MCP manager lifecycle."""

    def __init__(
        self,
        agent_config: AgentConfig,
        llm_config: LLMConfig,
        workspace_names: set[str],
        model_registry: ModelRegistry,
        manager_factory: ManagerFactory,
        *,
        provider_factory: ProviderFactory | None = None,
        prompt_builder: AgentPromptBuilder | None = None,
        source_extractor: SourceExtractor | None = None,
        tool_policy: AgentToolPolicy | None = None,
        grounding: GroundingValidator | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = agent_config
        self._llm_config = llm_config
        self._workspace_names = set(workspace_names)
        self._models = model_registry
        self._manager_factory = manager_factory
        self._provider_factory = provider_factory or model_registry.create_provider
        self._prompt = prompt_builder or AgentPromptBuilder()
        self._sources = source_extractor or SourceExtractor(agent_config.max_sources)
        self._policy = tool_policy or AgentToolPolicy()
        self._grounding = grounding or GroundingValidator()
        self._monotonic = monotonic

    async def run(self, request: AgentRunRequest) -> AgentAnswer:
        trace = await self._execute(request, capture_failure=False)
        if trace.final_answer is None:
            raise AgentNoFinalAnswer(trace.failure or "agent did not produce a final answer")
        return trace.final_answer

    async def run_with_trace(self, request: AgentRunRequest) -> AgentRunTrace:
        return await self._execute(request, capture_failure=True)

    async def available_tools(self, request: AgentRunRequest) -> list[MCPToolDefinition]:
        self._validate_request(request)
        manager = self._manager_factory()
        async with manager:
            return self._policy.filter(await manager.discover_tools(), request)

    async def _execute(self, request: AgentRunRequest, *, capture_failure: bool) -> AgentRunTrace:
        iterations: list[AgentIteration] = []
        try:
            answer = await self._run_loop(request, iterations)
            return AgentRunTrace(request=request, iterations=iterations, final_answer=answer)
        except RepositoryContextForgeError as exc:
            if not capture_failure:
                raise
            return AgentRunTrace(request=request, iterations=iterations, failure=str(exc))

    async def _run_loop(
        self, request: AgentRunRequest, iterations: list[AgentIteration]
    ) -> AgentAnswer:
        self._validate_request(request)
        selected_model = request.model_name or self._config.default_model
        if selected_model is None:
            selected_model = self._models.get_default_model_name()
        provider = self._provider_factory(selected_model)
        manager = self._manager_factory()
        started = self._monotonic()
        messages = [
            ChatMessage(role="system", content=self._prompt.build(request.workspace)),
            ChatMessage(role="system", content=self._prompt.tool_guidance()),
            ChatMessage(role="user", content=request.question),
        ]
        calls: list[AgentToolCall] = []
        observed: dict[tuple[str, int | None, int | None], AgentSourceReference] = {}
        fingerprints: dict[str, int] = {}
        result_chars = 0
        run_warnings: list[str] = []
        async with provider, manager:
            filtered = self._policy.filter(await manager.discover_tools(), request)
            registry = ToolRegistry(filtered, self._llm_config)
            llm_tools = registry.to_llm_tool_definitions()
            for index in range(1, self._config.max_tool_iterations + 1):
                self._check_message_limit(messages)
                iteration_started = self._monotonic()
                response = await provider.chat(
                    ChatRequest(
                        model=selected_model,
                        messages=messages,
                        tools=llm_tools,
                        temperature=0,
                    )
                )
                if not response.message.content and not response.message.tool_calls:
                    raise AgentNoFinalAnswer("model returned no answer or tool call")
                messages.append(response.message)
                iteration_calls: list[AgentToolCall] = []
                if response.message.tool_calls:
                    if len(response.message.tool_calls) > self._config.max_tool_calls_per_iteration:
                        raise AgentToolCallLimitReached(
                            "model exceeded the per-iteration tool-call limit"
                        )
                    for call in response.message.tool_calls:
                        if len(calls) >= self._config.max_total_tool_calls:
                            raise AgentToolCallLimitReached(
                                "agent exceeded the total tool-call limit"
                            )
                        record, tool_message, extracted, consumed = await self._execute_call(
                            manager,
                            registry,
                            call,
                            request.workspace,
                            index,
                            fingerprints,
                            self._config.max_total_tool_result_chars - result_chars,
                        )
                        calls.append(record)
                        iteration_calls.append(record)
                        result_chars += consumed
                        if result_chars >= self._config.max_total_tool_result_chars:
                            warning = "cumulative tool-result limit was reached"
                            if warning not in run_warnings:
                                run_warnings.append(warning)
                        for source in extracted:
                            observed.setdefault(
                                (source.relative_path, source.start_line, source.end_line), source
                            )
                        messages.append(tool_message)
                        if self._config.stop_on_tool_error and record.status != "success":
                            raise AgentToolRejected("agent stopped after a failed tool call")
                    iterations.append(
                        AgentIteration(
                            index=index,
                            model_response=response,
                            tool_calls=iteration_calls,
                            duration_ms=self._elapsed(iteration_started),
                        )
                    )
                    continue
                content = response.message.content
                if not content:
                    raise AgentNoFinalAnswer("model returned no final answer")
                if len(content) > self._config.max_answer_chars:
                    raise AgentAnswerTooLarge("model answer exceeds the configured limit")
                if response.finish_reason in {"length", "max_tokens"}:
                    run_warnings.append("model reported that the final answer was truncated")
                iterations.append(
                    AgentIteration(
                        index=index,
                        model_response=response,
                        duration_ms=self._elapsed(iteration_started),
                    )
                )
                grounded, sources, warnings, unsupported = self._grounding.validate(
                    content,
                    list(observed.values())[: self._config.max_sources],
                    require_sources=self._config.require_sources_for_repository_claims,
                )
                return AgentAnswer(
                    workspace=request.workspace,
                    model=selected_model,
                    question=request.question,
                    answer=grounded,
                    sources=sources,
                    tool_calls=calls,
                    iterations=index,
                    total_duration_ms=self._elapsed(started),
                    warnings=run_warnings + warnings,
                    unsupported_claims=unsupported,
                    truncated=response.finish_reason in {"length", "max_tokens"},
                )
        raise AgentIterationLimitReached("agent reached the configured iteration limit")

    async def _execute_call(
        self,
        manager: MCPClientManager,
        registry: ToolRegistry,
        call: ToolCall,
        workspace: str,
        iteration: int,
        fingerprints: dict[str, int],
        remaining_chars: int,
    ) -> tuple[AgentToolCall, ChatMessage, list[AgentSourceReference], int]:
        llm_name = call.name[:200]
        if remaining_chars <= 0:
            raise AgentToolCallLimitReached("agent reached the cumulative tool-result limit")
        try:
            qualified = registry.canonical_name_for_llm(llm_name)
        except ModelConfigurationError as exc:
            raise AgentUnknownTool("model requested an unknown tool") from exc
        tool = registry.get_tool(qualified)
        arguments = self._workspace_arguments(tool, call.arguments, workspace)
        encoded_arguments = json.dumps(
            arguments, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        if len(encoded_arguments) > self._config.max_tool_result_chars:
            raise AgentToolRejected("tool arguments exceed the configured limit")
        fingerprint = f"{qualified}:{encoded_arguments}"
        fingerprints[fingerprint] = fingerprints.get(fingerprint, 0) + 1
        if fingerprints[fingerprint] > self._config.duplicate_tool_call_limit:
            raise AgentDuplicateToolLoop("model repeated an identical tool call too many times")
        started = self._monotonic()
        try:
            validate_tool_arguments(tool, arguments)
            async with asyncio.timeout(self._config.tool_timeout_seconds):
                result = await manager.call_tool(
                    MCPToolCallRequest(qualified_name=qualified, arguments=arguments)
                )
            status: AgentToolStatus = "error" if result.is_error else "success"
            extracted = self._sources.extract(result)
            rendered = _render_result(result, extracted)
            error = "MCP tool returned an error result" if result.is_error else None
        except (MCPToolTimeout, TimeoutError) as exc:
            status, rendered, extracted, error = "timeout", "Status: timeout", [], str(exc)
        except MCPClientError as exc:
            status, rendered, extracted, error = (
                "rejected",
                f"Status: error\nError: {exc}",
                [],
                str(exc),
            )
        limit = min(self._config.max_tool_result_chars, max(0, remaining_chars))
        if len(rendered) > limit:
            marker = "\n[Tool result truncated by agent limit]"
            rendered = rendered[: max(0, limit - len(marker))] + marker[:limit]
            extracted = [source for source in extracted if source.relative_path in rendered]
        consumed = len(rendered)
        record = AgentToolCall(
            iteration=iteration,
            llm_tool_name=llm_name,
            qualified_tool_name=qualified,
            arguments=arguments,
            status=status,
            duration_ms=self._elapsed(started),
            result_chars=consumed,
            error=error,
        )
        return (
            record,
            ChatMessage(role="tool", content=rendered, name=llm_name, tool_call_id=call.id[:500]),
            extracted,
            consumed,
        )

    @staticmethod
    def _workspace_arguments(
        tool: MCPToolDefinition, arguments: dict[str, object], workspace: str
    ) -> dict[str, object]:
        updated = dict(arguments)
        properties = tool.input_schema.get("properties")
        declares_workspace = isinstance(properties, dict) and "workspace" in properties
        if not declares_workspace:
            return updated
        supplied = updated.get("workspace")
        if supplied is None:
            updated["workspace"] = workspace
        elif supplied != workspace:
            raise AgentToolRejected("model attempted to access a different workspace")
        return updated

    def _validate_request(self, request: AgentRunRequest) -> None:
        if request.workspace not in self._workspace_names:
            raise AgentToolRejected("selected workspace is not configured")
        if len(request.question) > self._config.max_user_message_chars:
            raise AgentInputTooLarge("agent question exceeds the configured limit")

    def _check_message_limit(self, messages: list[ChatMessage]) -> None:
        if len(messages) >= self._config.max_conversation_messages:
            raise AgentIterationLimitReached("agent conversation reached its message limit")

    def _elapsed(self, started: float) -> int:
        return max(0, round((self._monotonic() - started) * 1_000))


def _render_result(result: MCPToolResult, sources: list[AgentSourceReference]) -> str:
    lines = [
        f"Tool: {result.qualified_name}",
        f"Status: {'error' if result.is_error else 'success'}",
        f"Truncated: {str(result.truncated).lower()}",
    ]
    if result.structured_content is not None:
        lines.extend(
            [
                "",
                "Structured result:",
                json.dumps(result.structured_content, ensure_ascii=False, sort_keys=True),
            ]
        )
    else:
        text = [item.text for item in result.content if item.text is not None]
        if text:
            lines.extend(["", "Text result:", "\n".join(text)])
    if sources:
        lines.extend(["", "Sources detected:"])
        for source in sources:
            location = source.relative_path
            if source.start_line is not None:
                location += f":{source.start_line}"
                if source.end_line is not None and source.end_line != source.start_line:
                    location += f"-{source.end_line}"
            lines.append(f"- Source: {location}")
    return "\n".join(lines)
