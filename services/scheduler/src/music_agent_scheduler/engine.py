"""Queue planner — composes the pure primitives to fill N upcoming slots.

Deliberately synchronous and side-effect-free: the caller pre-fetches candidate
data and passes it in via providers, so the engine itself never touches the DB.
This keeps the whole planning path unit-testable without a database.
"""

from __future__ import annotations

from collections.abc import Callable

from music_agent_common.scheduling import (
    CandidateTrack,
    ParsedRules,
    PlannedSlot,
    SlotKind,
)
from music_agent_scheduler.core import pick_pool_track, resolve_slot, score_free_candidates

# A provider returns the ranked candidate list for a pool (by id) or the free set.
PoolProvider = Callable[[str], list[CandidateTrack]]
FreeProvider = Callable[[], list[CandidateTrack]]


def plan_queue(
    *,
    start_position: int,
    count: int,
    rules: ParsedRules,
    pool_provider: PoolProvider,
    free_provider: FreeProvider,
    recent_draws: dict[str, list[str]],
) -> tuple[list[PlannedSlot], dict[str, list[str]]]:
    """Plan ``count`` slots starting after ``start_position``.

    Returns the planned slots and the new per-pool draws to append to the recency
    window. Within a batch a track is never repeated; pool draws also respect the
    incoming recency window.
    """
    planned: list[PlannedSlot] = []
    new_draws: dict[str, list[str]] = {}
    used_in_batch: set[str] = set()
    recent_all: set[str] = {cid for ids in recent_draws.values() for cid in ids}
    free_candidates: list[CandidateTrack] | None = None

    for offset in range(1, count + 1):
        position = start_position + offset
        decision = resolve_slot(position, rules.slots)

        placed = False
        if decision.kind == SlotKind.POOL and decision.pool_id is not None:
            pool_id = decision.pool_id
            excluded = (
                set(recent_draws.get(pool_id, []))
                | set(new_draws.get(pool_id, []))
                | used_in_batch
            )
            catalog_id = pick_pool_track(pool_provider(pool_id), excluded, rules.filters)
            if catalog_id is not None:
                planned.append(
                    PlannedSlot(
                        position=position,
                        catalog_id=catalog_id,
                        selected_by=f"slot_rule:{pool_id}",
                        kind=SlotKind.POOL,
                        pool_id=pool_id,
                    )
                )
                new_draws.setdefault(pool_id, []).append(catalog_id)
                used_in_batch.add(catalog_id)
                placed = True
            # else: pool yielded nothing usable — fall through to a free slot.

        if placed:
            continue

        # Free slot (either resolved free, or a pool that couldn't be filled).
        if free_candidates is None:
            free_candidates = free_provider()
        ranked = score_free_candidates(
            free_candidates, rules.boosts, rules.filters, recent=recent_all | used_in_batch
        )
        catalog_id = next((cid for cid in ranked if cid not in used_in_batch), None)
        if catalog_id is None:
            continue  # nothing eligible to place in this slot
        planned.append(
            PlannedSlot(
                position=position,
                catalog_id=catalog_id,
                selected_by="free_slot:scorer",
                kind=SlotKind.FREE,
            )
        )
        used_in_batch.add(catalog_id)

    return planned, new_draws
