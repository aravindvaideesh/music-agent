# Image for the Python workspace. Used in Phase 1 to run Alembic migrations
# against Postgres; later phases reuse it to run the services.
FROM python:3.12-slim

# uv provides fast, reproducible installs and drives the workspace.
RUN pip install --no-cache-dir uv

# Copy bytecode eagerly and hardlink-free (safer across the Docker volume).
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Bring in the whole workspace, then resolve+install every member (--all-packages,
# since the root is virtual and has no deps of its own) plus the dev group, which
# is where alembic lives. No uv.lock is committed yet, so this resolves fresh;
# add `--frozen` once a lock is checked in.
COPY . .
RUN uv sync --all-packages

# Put the workspace venv on PATH so `alembic` / `uvicorn` resolve directly.
ENV PATH="/app/.venv/bin:$PATH"

# Default: apply migrations. Overridden per-service in docker-compose.
CMD ["alembic", "upgrade", "head"]
