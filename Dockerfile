FROM python:3.12-slim AS development

ARG UV_VERSION=0.6.14

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_CACHE_DIR=/home/app/.cache/uv \
    PATH=/opt/venv/bin:/usr/local/bin:$PATH

RUN apt-get update \
    && apt-get install --no-install-recommends -y bash ca-certificates git make \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir "uv==${UV_VERSION}" \
    && useradd --create-home --shell /bin/bash app

WORKDIR /app

# Resolve dependencies before copying application source so normal source edits
# do not invalidate the dependency installation layer.
COPY pyproject.toml README.md uv.lock ./
RUN uv sync --locked --dev --no-install-project

COPY src ./src
COPY tests ./tests
COPY AGENTS.md Makefile config.example.yaml config.docker.example.yaml ./
RUN chown -R app:app /app /opt/venv /home/app

USER app

RUN uv sync --locked --dev

COPY --chmod=755 scripts/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["sleep", "infinity"]
