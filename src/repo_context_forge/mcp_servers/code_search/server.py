"""Code-search FastMCP factory and stdio entry point."""

import argparse
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from repo_context_forge.config import ConfigurationError, Settings, load_config
from repo_context_forge.core.code_search import CodeSearchService
from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.core.factories import create_code_search_service

from .tools import register_code_search_tools


def create_code_search_mcp_server(
    config: Settings, service: CodeSearchService | None = None
) -> FastMCP:
    server = FastMCP("repo-context-forge-code-search")
    register_code_search_tools(server, service or create_code_search_service(config))
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the lexical code-search MCP server")
    parser.add_argument("--config", type=Path, default=None, help="Path to YAML configuration")
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        server = create_code_search_mcp_server(config)
    except (ConfigurationError, RepositoryContextForgeError) as exc:
        parser.error(str(exc))
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
