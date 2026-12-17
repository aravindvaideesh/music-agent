# Music Agent

An agentic playlist system for Apple Music: a thin iOS client plays music, a
Python backend owns taste modeling and a deterministic scheduler, and (from
Phase 2) an LLM agent working through four MCP servers handles natural-language
commands, drift correction, and nightly curation.

See [`docs/music-agent-spec.md`](docs/music-agent-spec.md) for the full
specification and [`docs/mcp-tool-contracts.md`](docs/mcp-tool-contracts.md) for
the authoritative MCP tool schemas.

## Status — Phase 1 (deterministic core), implemented

The deterministic core is built: the Postgres schema + Alembic, the pure
slot/filter/boost scheduler, the idempotent queue writer, the FastAPI surface
(auth, event ingest, queue + SSE, rules, music-token), and the real Apple-catalog
pool builder. The `orchestrator` and `mcp_*` services are still stubs — there is
no LLM or MCP code yet (that is Phase 2).

Run the API locally with `docker-compose up --build` (starts Postgres, applies
migrations, serves the API on `:8000`).

## Getting started

Two paths. The container path needs only Docker; the host path needs
[`uv`](https://docs.astral.sh/uv/) + Python 3.12.

**Docker only — brings up Postgres and applies migrations:**

```bash
docker compose up --build     # start Postgres 16, build image, run migrations once
```

`migrate` is a one-shot service: it waits for a healthy database, runs
`alembic upgrade head`, and exits. Re-run migrations any time with
`docker compose run --rm migrate`.

**Host toolchain — for development, tests, and linting:**

```bash
uv sync                       # install the workspace
cp .env.example .env          # local config
docker compose up -d postgres # just the database
uv run alembic upgrade head   # create the schema (against localhost:5432)
uv run pytest                 # run the (DB-free) schema smoke tests
```

## Layout

```
packages/common     shared schema, Pydantic models, db helpers
services/           api, scheduler, orchestrator, mcp_* servers, jobs (stubs)
alembic/            migrations
docs/               spec + MCP tool contracts
evals/              agent eval scenarios (Phase 4)
tests/              tests
```
