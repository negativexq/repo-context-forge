from collections.abc import Callable
from typing import Any

from repo_context_forge.mcp_servers.context.tools import register_context_tools
from repo_context_forge.models import (
    ContextPackFreshness,
    ContextPackValidationResult,
)


class FakeServer:
    def __init__(self) -> None:
        self.tools: dict[str, tuple[Callable[..., Any], str]] = {}

    def tool(
        self, *, name: str, description: str
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(function: Callable[..., Any]) -> Callable[..., Any]:
            self.tools[name] = (function, description)
            return function

        return decorator


class FakeContextService:
    def generate(self, workspace: str, **kwargs: object) -> object:
        return {"workspace": workspace}

    def validate(self, workspace: str) -> ContextPackValidationResult:
        return ContextPackValidationResult(workspace=workspace, valid=True)

    def get_freshness(self, workspace: str) -> ContextPackFreshness:
        return ContextPackFreshness(status="fresh")

    def inspect_manifest(self, workspace: str) -> object:
        return {"workspace": workspace}

    def create_task_bundle(self, workspace: str, request: object) -> object:
        return {"workspace": workspace}

    def list_artifacts(self, workspace: str) -> list[object]:
        return []

    def read_artifact(self, workspace: str, artifact_name: str, **kwargs: object) -> object:
        return {"workspace": workspace, "path": artifact_name}


def test_all_context_tools_are_registered_with_meaningful_descriptions() -> None:
    server = FakeServer()
    register_context_tools(server, FakeContextService())  # type: ignore[arg-type]
    assert set(server.tools) == {
        "generate_context_pack",
        "validate_context_pack",
        "get_context_pack_freshness",
        "inspect_context_manifest",
        "create_task_bundle",
        "list_context_artifacts",
        "read_context_artifact",
    }
    assert all(len(description) > 35 for _, description in server.tools.values())
    assert server.tools["validate_context_pack"][0]("repo").valid is True
