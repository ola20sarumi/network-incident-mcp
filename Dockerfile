# syntax=docker/dockerfile:1
#
# Three stages:
#   base    - Python, uv and the app's runtime dependencies
#   test    - base + dev tools, tests and evaluation data; runs the test suite
#   runtime - base + the generated database; what users run (the default target)
#
# Build and run the server:   docker build -t network-incident-mcp .
#                             docker run --rm -i network-incident-mcp
# Run the tests in Docker:    docker build --target test -t network-incident-mcp:test .
#                             docker run --rm network-incident-mcp:test

# ---------------------------------------------------------------------------
FROM python:3.12-slim AS base

# uv, pinned to the same version used for development.
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Install dependencies first: this layer is reused until the lock file changes.
COPY pyproject.toml uv.lock .python-version README.md ./
RUN uv sync --locked --no-dev --no-install-project

# Then install the app itself.
COPY src ./src
RUN uv sync --locked --no-dev

# ---------------------------------------------------------------------------
FROM base AS test

RUN uv sync --locked
COPY tests ./tests
COPY evaluation ./evaluation
COPY scripts ./scripts
CMD ["pytest", "-q"]

# ---------------------------------------------------------------------------
FROM base AS runtime

# Build the simulated database inside the image. The answer key is written to a
# temporary file and deleted in the same step, so it never ends up in the image.
RUN network-incident-seed --db /app/data/network.db --answer-key /tmp/answer_key.json \
    && rm /tmp/answer_key.json

# Run as an unprivileged user. The database is owned by root, so this user can
# only read it - a second layer of protection on top of the read-only connection.
RUN useradd --system --uid 10001 --no-create-home app
USER app

ENV NETWORK_INCIDENT_DB=/app/data/network.db

# MCP over stdio: run with "docker run -i" so the client can talk to it.
CMD ["network-incident-mcp"]
