"""Repository FastMCP server and stdio entry point."""

import argparse
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from repo_context_forge.config import ConfigurationError, load_config
from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.core.factories import create_repository_service

from .tools import register_repository_tools


def create_repository_mcp_server(config_path: Path | None = None) -> FastMCP:
    """Build a repository MCP server without parsing configuration at import time."""
    config = load_config(config_path)
    service = create_repository_service(config)
    server = FastMCP("repo-context-forge-repository")
    register_repository_tools(server, service)
    return server


def main() -> None:
    """Run the repository MCP server over stdio."""
    parser = argparse.ArgumentParser(description="Run the repo-context-forge repository MCP server")
    parser.add_argument("--config", type=Path, default=None, help="Path to YAML configuration")
    args = parser.parse_args()
    try:
        server = create_repository_mcp_server(args.config)
    except (ConfigurationError, RepositoryContextForgeError) as exc:
        parser.error(str(exc))
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
