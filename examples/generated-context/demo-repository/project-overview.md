# Project Overview

## Summary

Inference: This repository is classified as `cli_application`.
Evidence:
- Source: src/demo_app/main.py

Repository-provided description (bounded excerpt):

# Demo Repository

This synthetic Python application demonstrates a small service and repository
boundary. It stores named widgets in memory and exposes a console entry point.

```bash
python -m demo_app.main
pytest
```

Source: README.md:1-9

## Project Classification

- Primary: `cli_application`
- Confidence: `medium`
- This classification is an inference from deterministic evidence.
- Secondary: `infrastructure_project`, `python_library`

## Main Technologies

- `hatchling` (build) - Source: pyproject.toml
- `pydantic` (runtime) - Source: pyproject.toml

## Repository Statistics

- Bounded tree files: 9
- Bounded tree directories: 3
- Python symbols collected: 12
- Internal import edges: 5

## Key Files

- `README.md` (score 100): primary repository documentation
- `src/demo_app/main.py` (score 100): conventional application entry point, defines 2 exported Python symbol(s)
- `pyproject.toml` (score 95): Python project manifest
- `Dockerfile` (score 90): container build definition
- `compose.yml` (score 90): Compose definition
- `src/demo_app/service.py` (score 10): defines 2 exported Python symbol(s)
- `src/demo_app/repository.py` (score 5): defines 1 exported Python symbol(s)
- `tests/test_service.py` (score 5): defines 1 exported Python symbol(s)

## External Integrations

- Docker (container, high) - Source: Dockerfile
- Redis (cache, high) - Source: compose.yml

## Source Coverage

- Configuration files inspected: 3
- Python files scanned: 5

## Known Limitations

- Dependency inventory includes direct declarations only.
- Python relationships are static and do not resolve dynamic imports or dispatch.
- Warning: Workspace is not a Git repository top level.
