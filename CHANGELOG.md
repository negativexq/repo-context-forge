# Changelog

All notable changes to this project are documented in this file. The format is
based on Keep a Changelog.

## [0.2.0-alpha.1] - 2026-08-05

### Added

- Asynchronous Ollama-compatible local model provider and typed model registry.
- Stdio MCP client manager with deterministic discovery and normalization of 40
  tools across six local servers.
- Reversible provider-safe tool names and local JSON Schema argument validation.
- Stateless read-only repository agent with workspace locking, bounded
  sequential tool execution, source extraction, and structural citation checks.
- Model, MCP, and agent inspection commands for the `rcf` CLI.
- Glama server metadata and model-oriented Repository MCP tool descriptions.

### Security

- Context-generation and task-bundle tools are excluded from the agent's
  default 38-tool set.
- Model output, MCP schemas, arguments, results, and citations are treated as
  untrusted and validated through bounded project-owned models.

## [0.1.0] - 2026-08-04

### Added

- Secure named repository workspaces and bounded repository MCP tools.
- Deterministic lexical code search and environment/configuration discovery.
- Static Python AST symbol, reference, import, caller, and callee intelligence.
- Direct dependency parsing, internal Python import graphs, cycle detection, and
  rule-based external integration evidence.
- Allowlisted read-only local Git state, history, comparison, and changed-symbol
  analysis.
- Source-grounded deterministic context packs, manifests, freshness validation,
  and task-specific bundles.
- Docker-first Python 3.12 development environment, Typer CLI, seven MCP server
  entry points, tests, and public documentation.
