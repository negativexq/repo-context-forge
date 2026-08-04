"""Dependency intelligence FastMCP factory and stdio entry point."""

import argparse
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from repo_context_forge.config import ConfigurationError, Settings, load_config
from repo_context_forge.core.dependencies import DependencyAnalysisService
from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.core.factories import create_dependency_analysis_service

from .tools import register_dependency_tools


def create_dependency_mcp_server(
    config: Settings, service: DependencyAnalysisService | None = None
) -> FastMCP:
    server = FastMCP("repo-context-forge-dependencies")
    register_dependency_tools(server, service or create_dependency_analysis_service(config))
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the dependency intelligence MCP server")
    parser.add_argument("--config", type=Path, default=None, help="Path to YAML configuration")
    args = parser.parse_args()
    try:
        server = create_dependency_mcp_server(load_config(args.config))
    except (ConfigurationError, RepositoryContextForgeError) as exc:
        parser.error(str(exc))
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
