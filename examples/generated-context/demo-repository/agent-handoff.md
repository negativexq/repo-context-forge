# Agent Handoff

## Repository Identity

- Workspace: `demo-repository`
- Generated: `2026-08-04T15:00:34.157394+00:00`
- Git HEAD: `None`

## Read This First

This handoff is an index, not a substitute for reading the source files you modify.
Before editing, inspect the cited files and current repository state.
Generated context may be stale after repository changes.

## Project Summary

Inference: deterministic evidence classifies this repository as `cli_application`.

## Repository Navigation

- `README.md`: primary repository documentation
- `src/demo_app/main.py`: conventional application entry point, defines 2 exported Python symbol(s)
- `pyproject.toml`: Python project manifest
- `Dockerfile`: container build definition
- `compose.yml`: Compose definition
- `src/demo_app/service.py`: defines 2 exported Python symbol(s)
- `src/demo_app/repository.py`: defines 1 exported Python symbol(s)
- `tests/test_service.py`: defines 1 exported Python symbol(s)

## Important Modules and Symbols

- `demo_app.main.build_service` [function] - Source: src/demo_app/main.py:7-9
- `demo_app.main.main` [function] - Source: src/demo_app/main.py:12-15
- `demo_app.repository.WidgetRepository` [class] - Source: src/demo_app/repository.py:4-14
- `demo_app.repository.WidgetRepository.__init__` [method] - Source: src/demo_app/repository.py:7-8
- `demo_app.repository.WidgetRepository.add` [method] - Source: src/demo_app/repository.py:10-11
- `demo_app.repository.WidgetRepository.list_names` [method] - Source: src/demo_app/repository.py:13-14
- `demo_app.service.Widget` [class] - Source: src/demo_app/service.py:8-11
- `demo_app.service.WidgetService` [class] - Source: src/demo_app/service.py:14-26
- `demo_app.service.WidgetService.__init__` [method] - Source: src/demo_app/service.py:17-18
- `demo_app.service.WidgetService.create` [method] - Source: src/demo_app/service.py:20-23
- `demo_app.service.WidgetService.list_widgets` [method] - Source: src/demo_app/service.py:25-26
- `tests.test_service.test_create_and_list_widgets` [function] - Source: tests/test_service.py:5-9

## Architecture Snapshot

- `demo_app.main` -> `demo_app.repository` - Source: src/demo_app/main.py:3
- `demo_app.main` -> `demo_app.service` - Source: src/demo_app/main.py:4
- `demo_app.service` -> `demo_app.repository` - Source: src/demo_app/service.py:5
- `tests.test_service` -> `demo_app.repository` - Source: tests/test_service.py:1
- `tests.test_service` -> `demo_app.service` - Source: tests/test_service.py:2

## Development Commands

- `uv run demo-app` (unverified) - Source: pyproject.toml:1

## Current Git State

- Dirty: `False`
- Branch: `None`

## Constraints and Safety Rules

- Inspect current source before editing.
- Treat repository-relative paths as untrusted until validated.
- Do not assume static-analysis results provide runtime type resolution.

## Known Gaps

- Workspace is not a Git repository top level.

## Recommended First Inspection Steps

1. Read `AGENTS.md` when present.
2. Inspect the highest-scored key files relevant to the task.
3. Inspect cited symbols and their current callers/imports.
4. Re-check Git status before modifying files.

## Source Index

- Source: Dockerfile
- Source: README.md
- Source: compose.yml
- Source: pyproject.toml
- Source: src/demo_app/main.py
- Source: src/demo_app/repository.py
- Source: src/demo_app/service.py
- Source: tests/test_service.py
