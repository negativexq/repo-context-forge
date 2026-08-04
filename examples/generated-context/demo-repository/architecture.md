# Architecture

## Detected Components

- `demo_app` (top-level static Python module/package)
- `tests` (top-level static Python module/package)

## Internal Module Relationships

- `demo_app.main` -> `demo_app.repository` - Source: src/demo_app/main.py:3
- `demo_app.main` -> `demo_app.service` - Source: src/demo_app/main.py:4
- `demo_app.service` -> `demo_app.repository` - Source: src/demo_app/service.py:5
- `tests.test_service` -> `demo_app.repository` - Source: tests/test_service.py:1
- `tests.test_service` -> `demo_app.service` - Source: tests/test_service.py:2

## External Dependencies

- `hatchling` `>=1.25` (build) - Source: pyproject.toml
- `pydantic` `>=2.7,<3` (runtime) - Source: pyproject.toml

## External Integrations

- Docker: configuration, confidence `high` - Source: Dockerfile
- Redis: docker_image, confidence `high` - Source: compose.yml

## Runtime and Deployment Signals

- `src/demo_app/main.py`: conventional application entry point, defines 2 exported Python symbol(s)
- `Dockerfile`: container build definition
- `compose.yml`: Compose definition

## Static Dependency Cycles

No static internal import cycles were detected within analysis bounds.

## Architectural Inferences

Inference: The repository has a `cli_application` project shape.
Evidence:
- Source: src/demo_app/main.py

## Analysis Limitations

- Import edges are syntax-level and do not establish runtime call flow.
- Component purposes are not assigned without explicit evidence.
