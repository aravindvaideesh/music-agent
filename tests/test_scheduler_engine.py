"""Phase 1 acceptance: a simulated 30-track session over two pools.

Rules: every 3rd song Rahman, every 5th Ilaiyaraaja (higher priority). Verifies
slot placement (position 15 -> Ilaiyaraaja), no repeats within a pool, and that
free slots fill the rest.
"""

from __future__ import annotations

from music_agent_common.scheduling import (
    CandidateTrack,
    ParsedRules,
    PlannedSlot,
    SlotKind,
    SlotRule,
)
from music_agent_scheduler.engine import plan_queue


def _pool(prefix: str, n: int) -> list[CandidateTrack]:
    # Pre-ranked by global rank via descending affinity proxy.
    return [CandidateTrack(catalog_id=f"{prefix}{k}", global_rank=k) for k in range(1, n + 1)]


def _free(n: int) -> list[CandidateTrack]:
    return [CandidateTrack(catalog_id=f"f{k}", affinity=1.0 - k / 100) for k in range(1, n + 1)]


def _run_30() -> list[PlannedSlot]:
    rules = ParsedRules(
        slots=[
            SlotRule(rule_id="r", every=3, pool_id="rahman", priority=5),
            SlotRule(rule_id="i", every=5, pool_id="ilaiyaraaja", priority=10),
        ]
    )
    pools = {"rahman": _pool("R", 20), "ilaiyaraaja": _pool("I", 20)}
    planned, _ = plan_queue(
        start_position=0,
        count=30,
        rules=rules,
        pool_provider=lambda pid: pools[pid],
        free_provider=lambda: _free(30),
        recent_draws={},
    )
    return planned


def test_all_thirty_slots_filled() -> None:
    assert len(_run_30()) == 30


def test_pool_placement_by_position() -> None:
    by_pos = {p.position: p for p in _run_30()}
    # Multiples of 5 go to Ilaiyaraaja (wins collisions at 15 and 30).
    for pos in (5, 10, 15, 20, 25, 30):
        assert by_pos[pos].pool_id == "ilaiyaraaja", pos
    # Multiples of 3 that are not multiples of 5 go to Rahman.
    for pos in (3, 6, 9, 12, 18, 21, 24, 27):
        assert by_pos[pos].pool_id == "rahman", pos
    # A non-multiple is a free slot.
    assert by_pos[1].kind is SlotKind.FREE
    assert by_pos[7].kind is SlotKind.FREE


def test_collision_at_15_is_ilaiyaraaja() -> None:
    by_pos = {p.position: p for p in _run_30()}
    assert by_pos[15].selected_by == "slot_rule:ilaiyaraaja"


def test_no_repeats_within_pool() -> None:
    planned = _run_30()
    rahman = [p.catalog_id for p in planned if p.pool_id == "rahman"]
    ilaiya = [p.catalog_id for p in planned if p.pool_id == "ilaiyaraaja"]
    assert len(rahman) == len(set(rahman))
    assert len(ilaiya) == len(set(ilaiya))
    # 8 Rahman slots (multiples of 3 minus 15, 30) and 6 Ilaiyaraaja slots.
    assert len(rahman) == 8
    assert len(ilaiya) == 6


def test_recency_window_carries_across_batches() -> None:
    # A second batch, seeded with the first batch's draws, must not repeat them.
    rules = ParsedRules(slots=[SlotRule(rule_id="r", every=1, pool_id="rahman", priority=1)])
    pool = _pool("R", 10)
    first, draws = plan_queue(
        start_position=0,
        count=5,
        rules=rules,
        pool_provider=lambda pid: pool,
        free_provider=lambda: [],
        recent_draws={},
    )
    second, _ = plan_queue(
        start_position=5,
        count=5,
        rules=rules,
        pool_provider=lambda pid: pool,
        free_provider=lambda: [],
        recent_draws=draws,
    )
    first_ids = {p.catalog_id for p in first}
    second_ids = {p.catalog_id for p in second}
    assert first_ids.isdisjoint(second_ids)
