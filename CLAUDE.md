# Music Agent

Agentic Apple Music queue system. Read `docs/music-agent-spec.md` before
structural changes; `docs/mcp-tool-contracts.md` is authoritative for MCP tool
schemas — if an implementation and the contract disagree, fix the implementation
or update the doc in the same PR, never let them drift.

## Layout

`uv` workspace monorepo. `packages/common` is the only shared package (schema,
Pydantic boundary models, db session helpers); every service imports it and
never imports another service. Import names are namespaced: `music_agent_common`,
`music_agent_api`, `music_agent_scheduler`, `music_agent_mcp_catalog`, etc.

## Commands

```
uv sync                        # install workspace (common + all service members)
docker compose up --build      # postgres:16 + build image + run migrations once
docker compose up -d postgres  # just the database (for host-run dev)
docker compose run --rm migrate  # apply migrations in a container, on demand
uv run alembic upgrade head    # apply migrations from the host (needs uv + 3.12)
uv run pytest                  # tests
uv run mypy .                  # strict typing, must pass
uv run ruff check --fix .      # lint
```

Migrations run in a container via the `migrate` compose service (built from the
root `Dockerfile`, `uv sync` + `alembic upgrade head`), so a full host toolchain
is not required just to build the schema.

## Build phase

**Phase 1 (deterministic core) — implemented.** Present: the full Postgres schema
+ Alembic; the pure scheduler (`services/scheduler`: `core.py` primitives +
`engine.py` planner); the shared idempotent queue writer
(`packages/common/.../queue_writer.py`); the FastAPI surface (`services/api`:
auth/session, `/events` ingest, `/queue` + SSE, `/rules`, `/me/music-token`); and
the real Apple-catalog pool builder (`services/jobs` + `common/apple`).

Still **stubs**, arriving in Phase 2: `services/orchestrator` and `services/mcp_*`.
There is deliberately **no LLM or MCP code** yet — `anthropic`/`fastmcp` are not
dependencies.

Data-access note: sessions run with **autoflush off**, so any code that writes and
then reads back in the same request must `await session.flush()` first (see
`queue_writer.apply_queue_write`, `scheduling.set_now_playing`).

## Invariants (do not violate)

- No `user_id` in any MCP tool input/output; identity binds from bearer token.
- No LLM calls in `services/scheduler` or the `/events` path.
- Queue writes only via the idempotent shared writer in `packages/common`.
- Tool docstrings == contracts doc. Update both together.
- New agent behavior needs an eval scenario in `evals/`.

## Schema conventions

- Enum-like columns (`events.type`, `rules.type`/`scope`/`created_by`,
  `agent_runs.trigger`/`outcome`) are stored as plain `text`, not PG enums —
  allowed values are enforced by Pydantic enums at the service boundary
  (`packages/common/.../models/`), keeping migrations cheap.
- `pools` and `pool_tracks` are global/shared (no `user_id`); every other table
  is per-user.
- `pool_tracks.metadata` is exposed on the ORM model as `track_metadata`
  (`metadata` is reserved on SQLAlchemy declarative classes); the DB column name
  stays `metadata`.

## Style

Python 3.12, async throughout, Pydantic v2 models at boundaries, SQLAlchemy 2.0
async. Small PR-sized changes; tests alongside code.
