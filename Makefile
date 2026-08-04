.PHONY: install format lint typecheck test check doctor \
	docker-build docker-shell docker-format docker-lint docker-typecheck \
	docker-test docker-check docker-doctor docker-workspace-list docker-demo

DOCKER_COMPOSE ?= docker compose
DOCKER_SERVICE ?= repo-context-forge
DOCKER_RUN = $(DOCKER_COMPOSE) run --rm $(DOCKER_SERVICE)
DOCKER_RUN_LOCAL = $(DOCKER_COMPOSE) -f docker-compose.yml -f docker-compose.local.yml run --rm $(DOCKER_SERVICE)
DOCKER_DEMO_RUN = $(DOCKER_COMPOSE) run --rm --volume "$(CURDIR)/examples/demo-repository:/workspaces/demo-repository:ro" $(DOCKER_SERVICE)

install:
	uv sync

format:
	uv run ruff format .

lint:
	uv run ruff check .

typecheck:
	uv run mypy src

test:
	uv run pytest --cov=repo_context_forge --cov-report=term-missing

check: lint typecheck test

doctor:
	uv run rcf doctor

docker-build:
	$(DOCKER_COMPOSE) build $(DOCKER_SERVICE)

docker-shell:
	$(DOCKER_RUN) bash

docker-format:
	$(DOCKER_RUN) uv run ruff format .

docker-lint:
	$(DOCKER_RUN) uv run ruff check .

docker-typecheck:
	$(DOCKER_RUN) uv run mypy src

docker-test:
	$(DOCKER_RUN) uv run pytest --cov=repo_context_forge --cov-report=term-missing

docker-check:
	$(DOCKER_RUN) make check

docker-doctor:
	$(DOCKER_RUN) uv run rcf doctor

docker-workspace-list:
	@test -f docker-compose.local.yml || (printf '%s\n' 'docker-compose.local.yml is missing; copy docker-compose.local.example.yml and edit host paths.' >&2; exit 1)
	$(DOCKER_RUN_LOCAL) uv run rcf --config config.docker.yaml workspace list

docker-demo:
	$(DOCKER_DEMO_RUN) uv run rcf --config examples/demo-config.docker.yaml context generate demo-repository --force
	$(DOCKER_DEMO_RUN) uv run rcf --config examples/demo-config.docker.yaml context validate demo-repository
	$(DOCKER_DEMO_RUN) uv run rcf --config examples/demo-config.docker.yaml context bundle demo-repository understand-service --objective "Understand the service and repository interaction" --term service --term repository --file src/demo_app/service.py
	$(DOCKER_DEMO_RUN) uv run rcf --config examples/demo-config.docker.yaml context list demo-repository
