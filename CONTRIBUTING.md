# Contributing

## Development Setup

Use the Docker-first Python 3.12 environment. Host Python and host-installed
development tools are not required.

```bash
docker compose build repo-context-forge
docker compose run --rm repo-context-forge make check
```

Create a focused branch, keep commits scoped, and open a pull request that
explains behavior, tests, security impact, and documentation changes.

## Quality Checks

Run these checks before requesting review:

```bash
docker compose run --rm repo-context-forge uv run ruff format --check .
docker compose run --rm repo-context-forge uv run ruff check .
docker compose run --rm repo-context-forge uv run mypy src
docker compose run --rm repo-context-forge uv run pytest
```

Behavioral changes require deterministic tests. Path handling and other
security-sensitive changes require negative tests using temporary directories.
Unit tests must not require network access, an LLM, or a developer's local
repositories.

## Analysis Rules

- Preserve repository-relative source references and source grounding.
- Never import, execute, or install code from an analyzed repository.
- Never add unrestricted subprocess execution or Git mutation capabilities.
- Keep analyzed repository mounts read-only and output outside those repositories.
- Surface static-analysis limitations instead of fabricating results.
- Update the README and tool tests whenever an MCP tool or CLI command changes.
