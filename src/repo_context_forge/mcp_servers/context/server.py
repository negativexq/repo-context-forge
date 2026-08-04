"""Context-pack FastMCP factory and stdio entry point."""

import argparse
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from repo_context_forge.config import ConfigurationError, Settings, load_config
from repo_context_forge.context_engine import ContextPackGenerator
from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.core.factories import create_context_pack_generator

from .tools import register_context_tools


def create_context_mcp_server(
    config: Settings, service: ContextPackGenerator | None = None
) -> FastMCP:
    server = FastMCP("repo-context-forge-context")
    register_context_tools(server, service or create_context_pack_generator(config))
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the deterministic context-pack MCP server")
    parser.add_argument("--config", type=Path, default=None, help="Path to YAML configuration")
    args = parser.parse_args()
    try:
        server = create_context_mcp_server(load_config(args.config))
    except (ConfigurationError, RepositoryContextForgeError) as exc:
        parser.error(str(exc))
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
