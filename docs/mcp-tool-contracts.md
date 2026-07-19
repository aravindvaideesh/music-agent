# MCP Tool Contracts — Music Agent System

Four MCP servers expose the tool surface the agent reasons over. Design goals: coarse-grained tools, natural-language descriptions the model can reason about, user scoping enforced server-side, and one deliberately narrow side-effect surface.

---

## Cross-cutting conventions

**Transport.** Streamable HTTP. Each server is an independent process. Local dev may use stdio.

**User scoping (security invariant).** No tool accepts `user_id` as a parameter. The orchestrator opens each MCP session with an `Authorization: Bearer <session-token>` header; the server resolves the token to a user via the shared auth service and binds that identity for every tool call in the session. Model output can never redirect a call to another user's data. Tool schemas are therefore user-agnostic by construction.

**Identifiers.** `catalog_id` is always the Apple Music catalog song ID (string). `pool_id` is a stable slug (`rahman`, `ilaiyaraaja`, ...). `rule_id` is a server-generated UUID.

**Timestamps.** ISO-8601 UTC everywhere. Servers convert to the user's timezone only inside aggregations that are timezone-sensitive (e.g. time-of-day skip patterns), using the timezone stored on the user profile.

**Errors.** Tool errors return `isError: true` with a body:

```json
{ "code": "POOL_NOT_FOUND", "message": "No pool 'rehman'. Available: rahman, ilaiyaraaja, nineties_melody", "retryable": false }
```

Error messages are written for the model: they state what went wrong and what valid inputs look like, so the agent can self-correct in the next loop iteration instead of failing the task.

**Pagination.** None. Every list tool takes a `limit` and returns at most that many items, pre-ranked so the top of the list is the most relevant. Agents handle "give me the best N" far better than cursor pagination.

---

## 1. catalog-mcp

Read-only view over the Apple Music Catalog plus the pre-built, reconciled artist pools. Normalizes Apple's raw responses: composer attribution is already reconciled (name variants merged, singer-vs-composer confusion resolved), duplicates across albums/compilations collapsed to one canonical `catalog_id`.

### `list_pools`

> Lists the curated song pools available for this user, with track counts and a short description of each. Call this before referencing a pool by id if you are unsure which pools exist.

Input: none.

Output:
```json
{ "pools": [
  { "pool_id": "rahman", "display_name": "A. R. Rahman", "track_count": 412,
    "description": "Songs composed by A. R. Rahman across Tamil and Hindi film soundtracks" }
] }
```

### `get_pool_tracks`

> Returns the top-ranked tracks from a curated pool, excluding recently played songs. Ranking "personal" uses this user's listening history; "global" uses catalog popularity (use for users with little history, or for discovery). This is the primary way to pick songs from a known pool — prefer it over search_songs when a pool exists for the artist.

Input schema:
```json
{
  "pool_id":      { "type": "string" },
  "limit":        { "type": "integer", "default": 10, "maximum": 50 },
  "ranking":      { "type": "string", "enum": ["personal", "global"], "default": "personal" },
  "exclude_recent": { "type": "boolean", "default": true,
                      "description": "Skip tracks played for this user within the recency window (default 50 draws)" },
  "filters":      { "$ref": "#/definitions/track_filters" }
}
```

Output: `{ "tracks": [TrackSummary, ...] }` where

```json
TrackSummary = {
  "catalog_id": "1445923478",
  "title": "Nenjame",
  "album": "May Maadham",
  "primary_artist": "S. P. Balasubrahmanyam",
  "composer": "A. R. Rahman",
  "year": 1994,
  "duration_s": 312,
  "attributes": { "tempo_class": "mid", "mood_tags": ["melody", "romantic"], "language": "tamil" },
  "user_affinity": 0.82
}
```

`user_affinity` is null when ranking is global or history is insufficient.

### `search_songs`

> Searches the full Apple Music catalog (not just pools or the user's library). Use for artists or songs that have no curated pool, or for free-form requests ("that song from Roja"). Results are normalized: composer field is reconciled where known. Returns at most `limit` results ranked by relevance then popularity.

Input schema:
```json
{
  "query":   { "type": "string", "description": "Free-text: song title, artist, film name, or a combination" },
  "filters": { "$ref": "#/definitions/track_filters" },
  "limit":   { "type": "integer", "default": 10, "maximum": 25 }
}
```

Output: `{ "tracks": [TrackSummary, ...] }`

### `get_song_metadata`

> Fetches full metadata for specific catalog ids, including attributes needed for similarity reasoning (tempo class, mood tags, era, language). Batch up to 25 ids in one call rather than calling per song.

Input: `{ "catalog_ids": ["...", "..."] }` (max 25)
Output: `{ "tracks": [TrackSummary, ...], "not_found": ["..."] }`

### Shared `track_filters` definition

```json
{
  "language":    { "type": "string", "enum": ["tamil", "hindi", "telugu", "malayalam", "english"] },
  "era":         { "type": "string", "enum": ["pre_90s", "90s", "2000s", "2010s", "recent"] },
  "tempo_class": { "type": "string", "enum": ["slow", "mid", "high"] },
  "mood_tags":   { "type": "array", "items": { "type": "string" },
                   "description": "Any of: melody, romantic, energetic, devotional, sad, classical, folk, peppy" }
}
```

Mood/tempo attributes are derived offline by the pool-builder (Apple genre data + editorial playlists + an offline LLM tagging pass) and cached; they are not live Apple fields.

---

## 2. taste-mcp

Read-only, pre-aggregated view over the user's event history. Never returns raw events — every tool answers a question the agent would otherwise have to compute from hundreds of rows.

### `get_session_summary`

> Summarizes the current listening session: how many tracks played, skip rate, what was skipped early vs completed, and any pattern in the skips. Call this first when responding to a command like "play something different" or when diagnosing repeated skips.

Input: none.

Output:
```json
{
  "session_started_at": "2026-07-19T02:10:00Z",
  "tracks_played": 11,
  "completed": 6,
  "skipped": 5,
  "early_skips": 4,
  "skip_pattern": {
    "by_tempo": { "high": 4, "mid": 1, "slow": 0 },
    "by_era": { "recent": 3, "90s": 1 },
    "summary": "4 of 5 skips were high-tempo recent songs, skipped within 15 seconds"
  },
  "last_completed": [TrackSummary, TrackSummary],
  "active_pools_drawn": { "rahman": 4, "ilaiyaraaja": 2, "default": 5 }
}
```

The `summary` string matters: a one-sentence natural-language digest the model can quote in its reasoning.

### `get_recent_plays`

> Returns recently played tracks with completion status, most recent first. Use to answer "like the last song" style requests or to avoid repetition. Window is in hours; spans sessions.

Input: `{ "window_hours": { "default": 24, "maximum": 168 }, "limit": { "default": 20, "maximum": 100 } }`
Output: `{ "plays": [ { "track": TrackSummary, "played_at": "...", "outcome": "completed" | "skipped", "skip_position_s": 12 } ] }`

### `get_skip_patterns`

> Aggregates this user's skip behavior along one dimension over a time window. Use to ground decisions in evidence ("does he actually skip high-tempo songs in the morning?") rather than assumption.

Input:
```json
{
  "dimension":  { "type": "string", "enum": ["artist", "composer", "tempo_class", "era", "time_of_day", "mood_tag"] },
  "window_days": { "type": "integer", "default": 30, "maximum": 90 }
}
```

Output:
```json
{ "dimension": "tempo_class",
  "buckets": [
    { "key": "high", "plays": 84, "skips": 51, "skip_rate": 0.61, "median_skip_position_s": 14 },
    { "key": "mid",  "plays": 120, "skips": 22, "skip_rate": 0.18 }
  ],
  "summary": "High-tempo songs are skipped 61% of the time, usually within 15 seconds" }
```

### `get_affinity_scores`

> Scores candidate tracks against this user's taste model (0.0–1.0). Use to rank a candidate list from search_songs before queueing. Unknown songs get a model-estimated score with "estimated": true.

Input: `{ "catalog_ids": [...] }` (max 50)
Output: `{ "scores": [ { "catalog_id": "...", "score": 0.74, "estimated": false } ] }`

---

## 3. rules-mcp

CRUD over the user's scheduling rules. This is where natural language becomes persisted, deterministic behavior — the scheduler reads these rows; the agent writes them.

### Rule model

```json
{
  "rule_id": "uuid",
  "type": "slot" | "filter" | "boost",
  "spec": { ... },
  "priority": 10,
  "ttl_expires_at": "2026-07-19T04:00:00Z" | null,
  "scope": "session" | "persistent",
  "created_by": "user_command" | "agent_curation",
  "source_utterance": "every 3rd song should be rahman"
}
```

- `slot` spec: `{ "every": 3, "pool_id": "rahman" }` — deterministic slot assignment; collisions resolved by `priority` (higher wins).
- `filter` spec: `{ "exclude": { "mood_tags": ["sad"] } }` or `{ "exclude": { "tempo_class": "high" } }` — applies to all draws including free slots.
- `boost` spec: `{ "match": { "era": "90s" }, "weight": 1.5 }` — multiplies scores in free-slot ranking.

`source_utterance` preserves what the user actually said — used for display ("active because you asked: ...") and for auditing agent decisions.

### `list_rules`

> Lists this user's active rules, including temporary session rules and their expiry. Always call this before creating a rule, to avoid duplicates or contradictions with existing rules.

Input: `{ "include_expired": { "default": false } }`
Output: `{ "rules": [Rule, ...] }`

### `create_rule`

> Creates a scheduling rule. Use scope "session" with a ttl for temporary requests ("no sad songs this drive"); scope "persistent" only when the user clearly wants a standing preference ("always make every 3rd song Rahman"). If a new rule contradicts an existing one, deactivate the old one first and mention the replacement in your final response.

Input: `{ "type": ..., "spec": ..., "priority": ..., "scope": ..., "ttl_minutes": optional, "source_utterance": required }`
Output: `{ "rule": Rule }` or `CONFLICT` error naming the conflicting rule id.

Validation is strict: unknown `pool_id`, invalid mood tags, `every < 2`, or slot rules whose combined density exceeds 100% of slots all return errors with the valid options listed.

### `deactivate_rule`

> Deactivates a rule by id. Rules are never deleted — deactivation is reversible and auditable.

Input: `{ "rule_id": "..." }`
Output: `{ "rule": Rule }` (with `deactivated_at` set)

---

## 4. queue-mcp

The only server with playback side effects. Deliberately minimal: two tools, no deletes, idempotent writes.

### `get_queue`

> Returns what is currently playing and the upcoming queued tracks with which rule or pool selected each. Call before modifying the queue.

Input: none.
Output:
```json
{
  "now_playing": { "track": TrackSummary, "position_s": 84, "selected_by": "slot_rule:rahman" },
  "upcoming": [ { "track": TrackSummary, "selected_by": "free_slot:scorer" }, ... ],
  "session_position": 12
}
```

### `set_next_tracks`

> Replaces the upcoming queue (not the currently playing track) with the given tracks, in order. Maximum 5. Provide a one-sentence reason — it is shown to the user as the explanation for the change and logged for audit. This call is idempotent: repeating it with the same request_id has no additional effect.

Input:
```json
{
  "catalog_ids": { "type": "array", "maxItems": 5 },
  "reason":      { "type": "string", "description": "One sentence, user-facing, e.g. 'Switching to calmer 90s melodies since the last four high-tempo songs were skipped'" },
  "request_id":  { "type": "string", "description": "UUID generated per decision; dedupe key" }
}
```

Output: `{ "queued": [TrackSummary, ...], "rejected": [ { "catalog_id": "...", "why": "not_playable_in_region" } ] }`

Server-side guards (never delegated to the model): tracks must be playable for the user's storefront; recently-played duplicates are rejected; the currently playing track is never interrupted; queue writes are rate-limited per session.

---

## Scoping and deployment summary

| Server | Data scope | Backing | Side effects |
|---|---|---|---|
| catalog-mcp | Shared pools + per-user affinity overlay | Pool tables, Apple Catalog API, metadata cache | none |
| taste-mcp | Per-user | Event store aggregates | none |
| rules-mcp | Per-user | Rules table | writes rules |
| queue-mcp | Per-user session | Session store → push to iOS client | writes queue |

All four resolve identity from the session token; none accept user identifiers in tool input.
