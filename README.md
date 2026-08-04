# Repo Context Forge

Repo Context Forge is a local-first MCP-based repository intelligence platform. It inspects local codebases through deterministic and security-restricted analyzers, then produces compact, source-grounded context packs for coding agents such as Codex, Claude Code, and Cursor.

Current release: **v0.1.0 - Deterministic Repository Intelligence**

## Why This Exists

Coding agents often spend substantial time rebuilding the same repository map,
symbol index, dependency context, and current-state understanding. Repo Context
Forge makes that evidence reusable while preserving repository-relative file and
line references.

The platform operates locally. It does not send repository content to a hosted
model, execute analyzed code, or install dependencies from analyzed projects.

## What It Generates

```text
.context-output/<workspace>/
├── manifest.json
├── project-overview.md
├── repository-map.md
├── architecture.md
├── development-guide.md
├── current-state.md
├── risks-and-debt.md
├── agent-handoff.md
├── symbols.json
├── dependencies.json
├── integrations.json
├── git-state.json
└── bundles/
```

`agent-handoff.md` is the primary compact repository index. Bundles under
`bundles/` gather bounded evidence for a specific objective. Generated context
is an index, not a substitute for inspecting source files before editing them.

## Key Capabilities

- Secure named workspaces with path containment, denied-pattern, symlink, binary,
  and file-size controls.
- Deterministic repository trees, metadata, and bounded UTF-8 file reads.
- Lexical text, regex, definition, reference, environment-name, and config-file
  search without shell commands.
- Static Python AST symbols, imports, references, callers, callees, and bounded
  symbol source ranges without importing analyzed modules.
- Direct dependency declarations, Python internal import graphs, cycle detection,
  and rule-based integration evidence.
- Allowlisted read-only local Git status, history, revision comparison, file
  history, and changed-symbol analysis.
- Atomic, hash-validated context packs, freshness checks, and deterministic task
  bundles.

## Architecture

```mermaid
flowchart TD
    A[CLI / MCP Clients] --> B[Application Factories]
    B --> C[Repository Intelligence Services]
    C --> C1[Repository Access]
    C --> C2[Code Search]
    C --> C3[Python Symbols]
    C --> C4[Dependency Analysis]
    C --> C5[Read-Only Git Analysis]
    C --> C6[Context Pack Generation]
    C1 --> R[Read-Only Mounted Repositories]
    C2 --> R
    C3 --> R
    C4 --> R
    C5 --> R
    C6 --> O[Writable Context Output]
```

Typer and FastMCP are adapters. Domain services remain independent of both, and
application factories construct explicit dependencies without scanning a
repository during import.

## Quick Start

Prerequisites are Docker Desktop or a compatible Docker Engine with Docker
Compose. Host Python, `uv`, Ruff, mypy, and pytest are not required.

```bash
git clone https://github.com/negativexq/repo-context-forge.git
cd repo-context-forge

docker compose build repo-context-forge
docker compose run --rm repo-context-forge uv run rcf doctor
docker compose run --rm repo-context-forge uv run pytest
```

The development image uses Python 3.12, pinned `uv`, the committed `uv.lock`, a
non-root user, and the project installed in editable mode.

## Mounting Local Repositories

Copy the public examples and replace only the individual host repository paths:

```bash
cp docker-compose.local.example.yml docker-compose.local.yml
cp config.docker.example.yaml config.docker.yaml
```

Example mapping:

```text
Host:      /Users/example/projects/service-a
Container: /workspaces/service-a
```

Compose mounts each analyzed repository with `:ro`; configuration always uses
the container path. Never mount an entire home directory, SSH keys, cloud
credentials, Docker credentials, or global Git configuration.

```bash
docker compose \
  -f docker-compose.yml \
  -f docker-compose.local.yml \
  run --rm repo-context-forge \
  uv run rcf --config config.docker.yaml workspace list
```

Missing configured mounts fail with a safe invalid-workspace-root error.

## Generating a Context Pack

```bash
docker compose \
  -f docker-compose.yml \
  -f docker-compose.local.yml \
  run --rm repo-context-forge \
  uv run rcf --config config.docker.yaml \
  context generate service-a
```

Validate integrity and inspect freshness without regenerating:

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml run --rm repo-context-forge \
  uv run rcf --config config.docker.yaml context validate service-a

docker compose -f docker-compose.yml -f docker-compose.local.yml run --rm repo-context-forge \
  uv run rcf --config config.docker.yaml context freshness service-a
```

Generated output persists through the writable
`./.context-output:/app/.context-output` mount. Analyzed repository mounts remain
read-only. On macOS Docker Desktop, generated files are visible through the
normal bind-mounted project directory and retain Docker Desktop's mapped host
ownership behavior.

## Creating a Task Bundle

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml run --rm repo-context-forge \
  uv run rcf --config config.docker.yaml \
  context bundle service-a inspect-service \
  --objective "Understand the service and repository interaction" \
  --term service \
  --term repository
```

Task bundles rank validated seed files, lexical matches, Python symbols, static
calls and imports, module dependencies, relevant tests, and available local Git
evidence. They do not copy the complete repository.

For a self-contained public demonstration, run:

```bash
make docker-demo
```

This analyzes the synthetic read-only fixture under `examples/demo-repository`,
validates its pack, creates `bundles/understand-service.md`, and lists generated
artifacts.

## MCP Servers

Each FastMCP server runs independently over stdio and accepts `--config`:

| Entry point | Purpose | Tools |
| --- | --- | ---: |
| `rcf-mcp-repository` | Secure repository files and trees | 6 |
| `rcf-mcp-code-search` | Deterministic lexical search | 6 |
| `rcf-mcp-symbols` | Static Python AST intelligence | 8 |
| `rcf-mcp-dependencies` | Dependency and integration intelligence | 6 |
| `rcf-mcp-git` | Read-only local Git intelligence | 7 |
| `rcf-mcp-context` | Context packs and task bundles | 7 |

Example startup:

```bash
docker compose run --rm -i repo-context-forge \
  uv run rcf-mcp-context --config config.docker.yaml
```

Repository tools: `list_workspaces`, `get_repository_tree`, `find_files`,
`read_file`, `read_file_range`, `get_file_metadata`.

Code-search tools: `search_text`, `search_regex`, `find_definitions`,
`find_references`, `find_environment_variables`, `find_config_files`.

Symbol tools: `list_symbols`, `get_symbol`, `find_symbol_definitions`,
`find_symbol_references`, `get_module_imports`, `get_symbol_source`,
`get_callers`, `get_callees`.

Dependency tools: `get_external_dependencies`, `get_internal_dependency_graph`,
`find_dependency_cycles`, `find_external_integrations`,
`get_module_dependencies`, `find_dependency_usage`.

Git tools: `get_repository_state`, `get_git_status`, `get_recent_commits`,
`get_changed_files`, `compare_revisions`, `get_file_history`,
`get_recently_changed_symbols`.

Context tools: `generate_context_pack`, `validate_context_pack`,
`get_context_pack_freshness`, `inspect_context_manifest`,
`create_task_bundle`, `list_context_artifacts`, `read_context_artifact`.

## CLI Reference

All repository-specific commands use one global option:

```bash
rcf --config CONFIG workspace list
rcf --config CONFIG repo tree WORKSPACE
rcf --config CONFIG repo find WORKSPACE PATTERN
rcf --config CONFIG repo read WORKSPACE RELATIVE_PATH
rcf --config CONFIG repo read-range WORKSPACE RELATIVE_PATH START END
rcf --config CONFIG repo metadata WORKSPACE RELATIVE_PATH

rcf --config CONFIG search text WORKSPACE QUERY
rcf --config CONFIG search regex WORKSPACE PATTERN
rcf --config CONFIG search definitions WORKSPACE NAME
rcf --config CONFIG search references WORKSPACE NAME
rcf --config CONFIG search env WORKSPACE
rcf --config CONFIG search config-files WORKSPACE

rcf --config CONFIG symbols list WORKSPACE
rcf --config CONFIG symbols find WORKSPACE NAME
rcf --config CONFIG symbols get WORKSPACE QUALIFIED_NAME
rcf --config CONFIG symbols references WORKSPACE NAME
rcf --config CONFIG symbols imports WORKSPACE RELATIVE_PATH
rcf --config CONFIG symbols source WORKSPACE QUALIFIED_NAME
rcf --config CONFIG symbols callers WORKSPACE NAME
rcf --config CONFIG symbols callees WORKSPACE QUALIFIED_NAME

rcf --config CONFIG dependencies list WORKSPACE
rcf --config CONFIG dependencies graph WORKSPACE
rcf --config CONFIG dependencies cycles WORKSPACE
rcf --config CONFIG dependencies integrations WORKSPACE
rcf --config CONFIG dependencies module WORKSPACE MODULE_OR_PATH
rcf --config CONFIG dependencies usage WORKSPACE DEPENDENCY

rcf --config CONFIG git state WORKSPACE
rcf --config CONFIG git status WORKSPACE
rcf --config CONFIG git log WORKSPACE
rcf --config CONFIG git changed-files WORKSPACE
rcf --config CONFIG git compare WORKSPACE BASE TARGET
rcf --config CONFIG git file-history WORKSPACE RELATIVE_PATH
rcf --config CONFIG git changed-symbols WORKSPACE

rcf --config CONFIG context generate WORKSPACE
rcf --config CONFIG context validate WORKSPACE
rcf --config CONFIG context freshness WORKSPACE
rcf --config CONFIG context manifest WORKSPACE
rcf --config CONFIG context list WORKSPACE
rcf --config CONFIG context read WORKSPACE ARTIFACT
rcf --config CONFIG context bundle WORKSPACE NAME --objective OBJECTIVE
```

`rcf --version` and `rcf doctor` do not inspect repositories. Workspace
registration mutations remain service-level and in-memory; the CLI exposes only
`workspace list` rather than misleading non-persistent add/remove commands.

## Security Model

- Every repository path is resolved and checked for containment after symlink
  resolution.
- POSIX and Windows absolute paths, traversal, external symlinks, denied files,
  directories-as-files, oversized files, binary data, and invalid UTF-8 are
  rejected.
- Denied patterns such as `.env`, `*.pem`, `*.key`, `.git`, `node_modules`, and
  virtual environments take precedence over analysis patterns.
- Repository-wide scans are deterministic and bounded. Explicit denied reads
  fail rather than returning misleading empty results.
- Analyzed modules and dependency manifests are never imported or executed.
- Git is the only subprocess boundary. It uses argument lists, `shell=False`, a
  controlled environment, time/output bounds, and allowlisted read-only commands.
- Context output has a separate containment policy, fixed artifact names, atomic
  replacement, and validated SHA-256 manifest hashes.
- The container has no Docker socket, privileged mode, host networking, SSH
  forwarding, cloud credentials, or writable analyzed-repository mounts.

See [SECURITY.md](SECURITY.md) for vulnerability reporting.

## Deterministic Analysis and Limitations

Lexical search may include comments and strings and does not resolve symbol
identity. Python AST analysis excludes comments and strings but cannot fully
resolve dynamic dispatch, reflection, aliases, or dynamic imports. Only Python
has AST symbol support.

Dependency intelligence parses direct declarations from `pyproject.toml`,
requirements files, `setup.cfg`, static literal `setup.py`, and `package.json`.
It does not resolve transitive dependencies. Docker and Compose are parsed only
as infrastructure evidence. Integration detection is explicit and rule-based.

Git analysis is local and read-only. It returns metadata and changed ranges, not
full patches or remote state. Context classifications and architectural
interpretations are marked as inferences. Packs can become stale after source,
Git, configuration, or generator changes. No LLM, embedding model, semantic
search, remote API, or web UI is included in v0.1.0.

## Development

```bash
make docker-build
make docker-format
make docker-lint
make docker-typecheck
make docker-test
make docker-check
make docker-doctor
```

Local `uv` commands remain available, but Docker is the supported validation
environment. See [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md)
for engineering and source-grounding rules.

## Test and Quality Status

The v0.1.0 release baseline was verified in Docker:

```text
Python 3.12
110 tests passed
87% coverage
Ruff passed
mypy passed
```

The public CI workflow repeats formatting, linting, strict typing, and tests with
coverage on pushes and pull requests.

## Roadmap

Future directions are documented in [docs/ROADMAP.md](docs/ROADMAP.md). They are
plans, not commitments, and are not implemented in v0.1.0.

## License

Repo Context Forge is available under the [MIT License](LICENSE).
