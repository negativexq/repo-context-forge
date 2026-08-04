"""Python symbol FastMCP factory and stdio entry point."""

import argparse
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from repo_context_forge.config import ConfigurationError, Settings, load_config
from repo_context_forge.core.exceptions import RepositoryContextForgeError
from repo_context_forge.core.factories import create_python_symbol_service
from repo_context_forge.core.symbols import PythonSymbolService

from .tools import register_symbol_tools


def create_symbol_mcp_server(
    config: Settings, service: PythonSymbolService | None = None
) -> FastMCP:
    server = FastMCP("repo-context-forge-python-symbols")
    register_symbol_tools(server, service or create_python_symbol_service(config))
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Python symbol MCP server")
    parser.add_argument("--config", type=Path, default=None, help="Path to YAML configuration")
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        server = create_symbol_mcp_server(config)
    except (ConfigurationError, RepositoryContextForgeError) as exc:
        parser.error(str(exc))
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
