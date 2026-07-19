# Music Agent — Project Specification

An agentic playlist system for Apple Music. A thin iOS client plays music; a Python backend owns taste modeling and a deterministic scheduler; an LLM agent, working through four MCP servers, handles natural language commands, drift correction, and nightly curation. Built single-user first but multi-tenant by construction.

Companion document: `mcp-tool-contracts.md` (authoritative tool schemas for all four MCP servers). This spec references it rather than duplicating it.

## 1. Goals and non-goals

**Goals.** Replace Apple Music shuffle with a personalized queue driven by slot rules ("every 3rd song Rahman, every 5th Ilaiyaraaja"), skip/completion signals, and natural language control. Primary secondary goal: hands-on experience with agentic patterns — MCP tool design, orchestrator loops, interactive vs. batch agents, model tiering, evals.

**Non-goals.** No audio handling (DRM playback stays inside MusicKit on device). No influencing Apple's own shuffle — this app *is* the player. No LLM in the per-track hot path. No Android client in v1 (architecture must not preclude it).

## 2. Architecture overview

```mermaid
flowchart TD
  iOS[iOS app - MusicKit player] --> API[Backend core - FastAPI]
  API --> SCH[Deterministic scheduler]
  API --> ORC[Agent orchestrator]
  ORC --> CAT[catalog-mcp]
  ORC --> TST[taste-mcp]
  ORC --> RUL[rules-mcp]
  ORC --> QUE[queue-mcp]
  CAT --> AM[Apple Music Catalog API]
  TST --> PG[(Postgres)]
  RUL --> PG
  QUE --> PG
  SCH --> PG
  QUE -. SSE queue push .-> iOS
```

The scheduler is plain Python and runs on every track transition. The orchestrator runs only on three triggers: a natural language command, drift detection (3+ consecutive skips in a session), and the nightly curation job. Both paths converge on the same queue write.

```mermaid
sequenceDiagram
  autonumber
  participant iOS as iOS app
  participant API as FastAPI
  participant ORC as Orchestrator
  participant LLM as LLM
  participant MCP as MCP servers
  iOS->>API: POST /commands "something calmer"
  API->>ORC: trigger(command, session ctx)
  ORC->>LLM: system prompt + context + tool defs
  loop until final response or budget exhausted
    LLM-->>ORC: tool_use block
    ORC->>MCP: execute tool (identity bound server-side)
    MCP-->>ORC: result
    ORC->>LLM: tool_result
  end
  MCP-->>iOS: SSE queue_updated
  ORC-->>iOS: confirmation text
```

## 3. Tech stack

Python 3.12. FastAPI + Uvicorn for the backend API. FastMCP (official MCP Python SDK) for the four MCP servers, streamable HTTP transport, one process each. Postgres 16 with SQLAlchemy 2.0 async (asyncpg driver) and Alembic migrations. Pydantic v2 models at every boundary. APScheduler for the pool-builder and nightly curation jobs. `sse-starlette` for queue push to the client. Anthropic Python SDK behind a thin model-adapter interface so the model per trigger is config, not code. Tooling: `uv` for dependency management, `ruff` for lint/format, `mypy --strict`, `pytest` + `pytest-asyncio`. Single repo, monorepo layout.

## 4. Repository layout

```
music-agent/
  pyproject.toml
  CLAUDE.md
  docs/
    music-agent-spec.md
    mcp-tool-contracts.md
  packages/
    common/            # shared Pydantic models: TrackSummary, Rule, events; db session helpers
  services/
    api/               # FastAPI app: auth, events, commands, SSE, session state
    scheduler/         # deterministic slot resolver + scorer (imported by api)
    orchestrator/      # agent loop, context assembly, model adapter, prompts/
    mcp_catalog/       # catalog-mcp server
    mcp_taste/         # taste-mcp server
    mcp_rules/         # rules-mcp server
    mcp_queue/         # queue-mcp server
    jobs/              # pool builder, mood tagger, nightly curation entrypoints
  evals/               # scenario fixtures + harness (phase 4)
  tests/
  docker-compose.yml   # postgres + all services for local dev
```

`common` is the only shared package; services import it, never each other. MCP servers talk to Postgres directly (they are the data owners for their domain), not through the API.

## 5. Data model (Postgres)

```
users            (id uuid pk, apple_storefront text, timezone text, created_at)
sessions         (token_hash text pk, user_id fk, expires_at)          -- opaque token, SHA-256 hashed
music_tokens     (user_id pk, encrypted_token bytea, updated_at)       -- Apple Music User Tokens, encrypted at rest
events           (id bigserial pk, user_id fk, catalog_id text, type text,   -- track_started|track_completed|track_skipped
                  position_s int, context jsonb, occurred_at timestamptz)
                  -- index (user_id, occurred_at desc)
listen_sessions  (id uuid pk, user_id fk, started_at, position_counter int, recent_draws jsonb)
rules            (id uuid pk, user_id fk, type text, spec jsonb, priority int,
                  scope text, ttl_expires_at timestamptz null, source_utterance text,
                  created_by text, deactivated_at timestamptz null)
pools            (pool_id text pk, display_name text, description text)          -- shared, global
pool_tracks      (pool_id fk, catalog_id text, metadata jsonb, global_rank int)  -- shared, global
user_track_stats (user_id fk, catalog_id text, plays int, completes int, skips int,
                  affinity numeric, last_played_at, pk (user_id, catalog_id))
queue_state      (user_id pk, now_playing jsonb, upcoming jsonb, updated_at)
queue_writes     (request_id uuid pk, user_id fk, applied_at)                    -- idempotency ledger
agent_runs       (id uuid pk, user_id fk, trigger text, model text, tool_calls jsonb,
                  outcome text, latency_ms int, cost_estimate numeric, created_at)  -- audit + eval source
```

Shared vs per-user: `pools`/`pool_tracks` are global; everything else carries `user_id`. Affinity is a per-user overlay on shared pool data.

## 6. Backend API surface (FastAPI)

```
POST /auth/register, /auth/login          -> opaque session token
PUT  /me/music-token                      -> store MusicKit user token (encrypted)
POST /events                              -> batch event ingest from iOS
GET  /queue/stream                        -> SSE: queue_updated pushes
GET  /queue                               -> current queue snapshot
POST /commands                            -> natural language command; invokes orchestrator
GET  /rules, POST /rules/{id}/deactivate  -> rule visibility/control in the UI
```

Auth middleware resolves the opaque token to `user_id` and attaches it to request state. The same session token is what the orchestrator forwards to MCP servers as the bearer header — MCP servers resolve identity themselves and never trust a user id in tool input (see contracts doc, cross-cutting conventions).

## 7. Deterministic scheduler

Runs on every track transition and whenever `upcoming` drops below 3 tracks. Pure functions in `services/scheduler`, fully unit-testable, zero LLM.

Algorithm per slot: increment `position_counter`; collect active slot rules (`ttl` not expired); matching rules are those where `position % every == 0`; highest `priority` wins; on no match, the slot is free. For a pool slot, draw the top track from `pool_tracks` ranked by `user_track_stats.affinity` falling back to `global_rank`, excluding `recent_draws` (a per-pool decay window of 50 draws stored on `listen_sessions`). For a free slot, score a candidate set (recent-history nearest neighbors by attributes + affinity + recency penalty). Apply active `filter` rules to every draw; apply `boost` rules to free-slot scoring only. Write via the same code path queue-mcp uses (shared function in `common`), including the `queue_writes` idempotency check.

Session definition: a `listen_session` resets after 4 hours of inactivity; `position_counter` resets with it.

## 8. Agent orchestrator

Hand-rolled loop in `services/orchestrator` — deliberately no framework in v1.

Loop skeleton: assemble context → call model with tool definitions from connected MCP servers → while the response contains `tool_use` blocks, execute each against the right MCP session, append `tool_result` blocks, call the model again → on a final text response, return it to the API. Hard budgets enforced by the loop, not the model: max 8 tool calls per run, 4 s wall-clock for interactive triggers (on timeout, the deterministic pick stands and the agent's changes apply from the next track), 60 s for nightly runs. Every run writes an `agent_runs` row.

Context assembly per trigger. Interactive command: the utterance, `get_session_summary`-equivalent digest (pre-fetched by the orchestrator so the model can skip one round trip), active rules, current queue. Drift: session summary + the skipped tracks' attributes. Nightly: week-level aggregates + rule inventory. Context is rendered as a compact structured block in the user message, not stuffed into the system prompt.

System prompt lives in `services/orchestrator/prompts/` as versioned files. Core content: role ("you adjust a music queue for one user"), the decision policy (prefer pools over search; create session-scoped rules with TTLs for temporary requests; always end interactive runs with either a queue write or an explicit statement that no change was needed; one sentence user-facing reason on every queue write), and refusal of out-of-scope requests (anything that is not queue/rules/taste).

Model adapter: `Protocol` with `complete(messages, tools) -> ModelResponse`, one implementation per provider. Model choice per trigger comes from config: `interactive: <cheap-fast>`, `drift: <cheap-fast>`, `nightly: <mid-tier>`. During development, run a strong model until the loop and tools are proven, then ratchet down and use `evals/` to validate.

## 9. MCP servers

Authoritative contracts in `mcp-tool-contracts.md`. Implementation notes: FastMCP with tools as decorated async functions; docstrings are the tool descriptions — treat them as the highest-leverage prompt text in the repo and keep them in sync with the contracts doc. Auth middleware on each server resolves the bearer token and binds `user_id` into a contextvar the tool implementations read. Error responses follow the contracts' error convention: state what went wrong and enumerate valid inputs, because the error text is the model's next input. queue-mcp enforces server-side guards (playability by storefront, duplicate rejection, never touch the now-playing track, per-session write rate limit, `queue_writes` idempotency).

## 10. Jobs

**Pool builder** (nightly): for each configured pool artist, query the Apple Catalog API by name variants and by artist→albums→tracks traversal, filter on `composerName` where present, deduplicate across compilations to canonical catalog ids, upsert `pool_tracks` with `global_rank` from popularity. Name-variant lists and merge rules live in config, not code.

**Mood tagger** (batch, infrequent): for pool tracks lacking `mood_tags`/`tempo_class`, batch metadata (title, film, year, genre) through a cheap LLM with a fixed tag vocabulary (the enum in the contracts doc), cache results permanently. Deterministic re-runs: same input → skip.

**Nightly curation** (per user, fan-out with bounded concurrency, failures isolated per user): agent run over the week's aggregates; may re-rank pool affinities and *propose* rules — proposals surface in the app for one-tap acceptance, they are not auto-activated.

## 11. Build phases and acceptance criteria

**Phase 1 — deterministic core (no LLM).** Postgres schema + Alembic; auth + session endpoints; event ingest; scheduler with slot/filter/boost rules; queue state + SSE; pool builder for `rahman` and `ilaiyaraaja`. Accept: with rules `{rahman, every:3}` and `{ilaiyaraaja, every:5, priority higher}`, a simulated 30-track session places pools on the correct positions (15 → Ilaiyaraaja), never repeats within the recency window, and unit tests cover slot collision, TTL expiry, and idempotent queue writes.

**Phase 2 — MCP + interactive agent.** Four FastMCP servers per the contracts; orchestrator loop + model adapter; `POST /commands` wired through. Accept: "every 4th song should be a 90s melody" creates a correct persisted rule; "something calmer for this drive" creates a TTL'd session filter and requeues with a reason; a run never exceeds tool/latency budgets; an invalid pool name self-corrects within the loop via the error message; cross-user isolation test proves a token for user A can never read or write user B via any tool.

**Phase 3 — drift trigger.** Skip-streak detection invokes the agent with a drift context. Accept: 3 early skips in a simulated session produce a requeue with a reason grounded in the actual skip pattern, and the deterministic path continues untouched when the agent times out.

**Phase 4 — nightly curation + evals + tiering.** Curation job with fan-out; `evals/` harness with 30+ recorded scenarios scoring tool-call validity, task success, latency, and cost per run (seeded from `agent_runs`); model-per-trigger config finalized from eval numbers. Accept: eval report comparing at least two models per trigger; curation proposals appear without auto-activating.

Phase 1 is deliberately LLM-free: it builds every backing service the MCP tools wrap, so phase 2 is thin adapters over proven code.

## 12. Guardrails (repo-wide invariants)

The model never receives or produces user identifiers; identity binds from the session token server-side. The LLM is never in the per-track path; all agent entry points are the three triggers. All queue writes go through the idempotency ledger. Rules are deactivated, never deleted. Every agent side effect carries a user-facing reason and an `agent_runs` audit row. `mypy --strict` passes; Pydantic validates every service boundary; no raw dict passing between services.

## 13. Suggested CLAUDE.md starter

```markdown
# Music Agent
Agentic Apple Music queue system. Read docs/music-agent-spec.md before structural
changes; docs/mcp-tool-contracts.md is authoritative for MCP tool schemas — if an
implementation and the contract disagree, fix the implementation or update the doc
in the same PR, never let them drift.

## Commands
uv sync                      # install
docker compose up -d         # postgres + services
uv run pytest                # tests
uv run mypy .                # strict typing, must pass
uv run ruff check --fix .    # lint

## Invariants (do not violate)
- No user_id in any MCP tool input/output; identity binds from bearer token.
- No LLM calls in services/scheduler or the /events path.
- Queue writes only via the idempotent shared writer in packages/common.
- Tool docstrings == contracts doc. Update both together.
- New agent behavior needs an eval scenario in evals/.

## Style
Python 3.12, async throughout, Pydantic v2 models at boundaries,
SQLAlchemy 2.0 async. Small PR-sized changes; tests alongside code.
```
