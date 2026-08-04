"""In-memory workspace registry."""

import re
from collections.abc import Mapping
from pathlib import Path

from repo_context_forge.config import WorkspaceConfig
from repo_context_forge.models import Workspace

from .exceptions import (
    InvalidWorkspaceName,
    InvalidWorkspaceRoot,
    WorkspaceAlreadyExists,
    WorkspaceNotFound,
)

_WORKSPACE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class WorkspaceRegistry:
    """Resolve and manage configured and runtime-only workspaces."""

    def __init__(self, configured_workspaces: Mapping[str, WorkspaceConfig]) -> None:
        self._workspaces: dict[str, Workspace] = {}
        for name, config in configured_workspaces.items():
            self._validate_name(name)
            if name in self._workspaces:
                raise WorkspaceAlreadyExists(f"workspace already exists: {name}")
            self._workspaces[name] = self._build_workspace(name, config.path)

    def list_workspaces(self) -> list[Workspace]:
        """Return workspaces in deterministic name order."""
        return [self._workspaces[name] for name in sorted(self._workspaces)]

    def get_workspace(self, name: str) -> Workspace:
        """Return a registered workspace by name."""
        try:
            return self._workspaces[name]
        except KeyError as exc:
            raise WorkspaceNotFound(f"workspace not found: {name}") from exc

    def register_workspace(self, name: str, path: Path) -> Workspace:
        """Register a runtime workspace without persisting YAML configuration."""
        self._validate_name(name)
        if name in self._workspaces:
            raise WorkspaceAlreadyExists(f"workspace already exists: {name}")
        workspace = self._build_workspace(name, path)
        self._workspaces[name] = workspace
        return workspace

    def remove_workspace(self, name: str) -> None:
        """Remove a registry entry without touching the repository directory."""
        if name not in self._workspaces:
            raise WorkspaceNotFound(f"workspace not found: {name}")
        del self._workspaces[name]

    @staticmethod
    def _validate_name(name: str) -> None:
        if not _WORKSPACE_NAME.fullmatch(name):
            raise InvalidWorkspaceName("workspace name must match ^[A-Za-z0-9][A-Za-z0-9._-]*$")

    @staticmethod
    def _build_workspace(name: str, path: Path) -> Workspace:
        root = path.expanduser().resolve()
        if not root.exists() or not root.is_dir():
            raise InvalidWorkspaceRoot(f"workspace root is not a directory: {name}")
        return Workspace(name=name, root=root)
