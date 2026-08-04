# Task Context Bundle

## Objective

Understand the service and repository interaction

## Selected Files

- `src/demo_app/service.py` (score 155): explicit seed file, lexical match: repository, lexical match: service
- `src/demo_app/main.py` (score 55): lexical match: repository, lexical match: service
- `tests/test_service.py` (score 45): lexical match: repository, lexical match: service
- `README.md` (score 15): lexical match: repository, lexical match: service
- `compose.yml` (score 5): lexical match: service
- `src/demo_app/repository.py` (score 5): lexical match: repository

## Relevant Symbols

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

## Imports and Dependencies

- `demo_app.main` -> `demo_app.service` - Source: src/demo_app/main.py:4
- `tests.test_service` -> `demo_app.service` - Source: tests/test_service.py:2
- `demo_app.service` -> `demo_app.repository` - Source: src/demo_app/service.py:5
- `demo_app.main` -> `demo_app.repository` - Source: src/demo_app/main.py:3
- `demo_app.main` -> `demo_app.service` - Source: src/demo_app/main.py:4
- `tests.test_service` -> `demo_app.repository` - Source: tests/test_service.py:1
- `tests.test_service` -> `demo_app.service` - Source: tests/test_service.py:2
- `demo_app.main` -> `demo_app.repository` - Source: src/demo_app/main.py:3
- `demo_app.service` -> `demo_app.repository` - Source: src/demo_app/service.py:5
- `tests.test_service` -> `demo_app.repository` - Source: tests/test_service.py:1

## Call Relationships

- `demo_app.main.build_service` calls `WidgetService` - Source: src/demo_app/main.py:9
- `demo_app.main.build_service` calls `WidgetRepository` - Source: src/demo_app/main.py:9
- `demo_app.main.main` calls `build_service` - Source: src/demo_app/main.py:14
- `demo_app.main.main` calls `create` - Source: src/demo_app/main.py:14
- `demo_app.main.main` calls `print` - Source: src/demo_app/main.py:15
- `demo_app.repository.WidgetRepository.add` calls `self._names.append` - Source: src/demo_app/repository.py:11
- `demo_app.repository.WidgetRepository.list_names` calls `list` - Source: src/demo_app/repository.py:14
- `demo_app.service.WidgetService.create` calls `Widget` - Source: src/demo_app/service.py:21
- `demo_app.service.WidgetService.create` calls `self._repository.add` - Source: src/demo_app/service.py:22

## Relevant Tests

- `tests/test_service.py`

## Recent Changes

Git context was unavailable.

## Suggested Inspection Order

1. `src/demo_app/service.py` (deterministic rank: 155)
2. `src/demo_app/main.py` (deterministic rank: 55)
3. `tests/test_service.py` (deterministic rank: 45)
4. `README.md` (deterministic rank: 15)
5. `compose.yml` (deterministic rank: 5)
6. `src/demo_app/repository.py` (deterministic rank: 5)

## Sources

- Source: src/demo_app/service.py
- Source: src/demo_app/main.py
- Source: tests/test_service.py
- Source: README.md
- Source: compose.yml
- Source: src/demo_app/repository.py

## Retrieval Limitations

- Lexical terms: interaction, repository, service. Comments and strings may match.
- Python call and import relationships are static and not type-resolved.
- This bundle is an index; inspect current cited source before editing.
