"""Unit tests for the pure scheduler primitives."""

from __future__ import annotations

from music_agent_common.scheduling import (
    BoostRule,
    CandidateTrack,
    FilterRule,
    SlotKind,
    SlotRule,
)
from music_agent_scheduler.core import (
    pick_pool_track,
    resolve_slot,
    score_free_candidates,
)

RAHMAN = SlotRule(rule_id="r", every=3, pool_id="rahman", priority=5)
ILAIYA = SlotRule(rule_id="i", every=5, pool_id="ilaiyaraaja", priority=10)


def test_free_slot_when_no_rule_matches() -> None:
    assert resolve_slot(1, [RAHMAN, ILAIYA]).kind is SlotKind.FREE
    assert resolve_slot(7, [RAHMAN, ILAIYA]).kind is SlotKind.FREE


def test_single_rule_match() -> None:
    d = resolve_slot(3, [RAHMAN, ILAIYA])
    assert d.kind is SlotKind.POOL and d.pool_id == "rahman"
    d = resolve_slot(5, [RAHMAN, ILAIYA])
    assert d.kind is SlotKind.POOL and d.pool_id == "ilaiyaraaja"


def test_slot_collision_resolved_by_priority() -> None:
    # Position 15 matches both (15%3==0 and 15%5==0); higher priority wins.
    d = resolve_slot(15, [RAHMAN, ILAIYA])
    assert d.pool_id == "ilaiyaraaja"
    assert d.rule_id == "i"


def test_pool_pick_skips_recent() -> None:
    cands = [CandidateTrack(catalog_id=c) for c in ("a", "b", "c")]
    assert pick_pool_track(cands, excluded={"a"}, filters=[]) == "b"


def test_pool_pick_relaxes_when_all_recent() -> None:
    cands = [CandidateTrack(catalog_id=c) for c in ("a", "b")]
    # Everything is recent -> relax rather than return nothing.
    assert pick_pool_track(cands, excluded={"a", "b"}, filters=[]) == "a"


def test_filter_excludes_by_tempo() -> None:
    cands = [
        CandidateTrack(catalog_id="hi", tempo_class="high"),
        CandidateTrack(catalog_id="mid", tempo_class="mid"),
    ]
    f = FilterRule(rule_id="f", exclude_tempo_class="high")
    assert pick_pool_track(cands, excluded=set(), filters=[f]) == "mid"


def test_filter_excludes_by_mood() -> None:
    cands = [
        CandidateTrack(catalog_id="sad", mood_tags=frozenset({"sad"})),
        CandidateTrack(catalog_id="happy", mood_tags=frozenset({"peppy"})),
    ]
    f = FilterRule(rule_id="f", exclude_mood_tags=frozenset({"sad"}))
    assert pick_pool_track(cands, excluded=set(), filters=[f]) == "happy"


def test_free_scoring_orders_by_affinity() -> None:
    cands = [
        CandidateTrack(catalog_id="low", affinity=0.2),
        CandidateTrack(catalog_id="high", affinity=0.9),
    ]
    assert score_free_candidates(cands, [], [], recent=set())[0] == "high"


def test_free_scoring_boost_lifts_match() -> None:
    cands = [
        CandidateTrack(catalog_id="plain", affinity=0.5),
        CandidateTrack(catalog_id="nineties", affinity=0.4, era="90s"),
    ]
    boost = BoostRule(rule_id="b", weight=2.0, match_era="90s")
    # Without the boost, "plain" (0.5) outranks "nineties" (0.4); the 2x boost flips it.
    assert score_free_candidates(cands, [], [], recent=set())[0] == "plain"
    assert score_free_candidates(cands, [boost], [], recent=set())[0] == "nineties"


def test_free_scoring_recency_penalty() -> None:
    cands = [
        CandidateTrack(catalog_id="fresh", affinity=0.5),
        CandidateTrack(catalog_id="stale", affinity=0.8),
    ]
    # stale scores higher normally, but a recency penalty (0.8*0.5=0.4) drops it.
    assert score_free_candidates(cands, [], [], recent={"stale"})[0] == "fresh"
