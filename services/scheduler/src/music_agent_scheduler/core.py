"""Pure scheduler primitives — no I/O, no LLM, fully unit-testable.

Every function here takes plain ``common.scheduling`` value types and returns a
decision. The engine (``engine.py``) composes them to fill a queue.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from music_agent_common.scheduling import (
    BoostRule,
    CandidateTrack,
    FilterRule,
    SlotDecision,
    SlotKind,
    SlotRule,
)


def resolve_slot(position: int, slot_rules: Sequence[SlotRule]) -> SlotDecision:
    """Decide what kind of track fills ``position``.

    A slot rule matches when ``position % every == 0``. On multiple matches the
    highest ``priority`` wins (spec §7); ties break toward the rarer cadence
    (larger ``every``) then ``rule_id`` for determinism. No match => a free slot.
    """
    matching = [r for r in slot_rules if r.every > 0 and position % r.every == 0]
    if not matching:
        return SlotDecision(kind=SlotKind.FREE)
    best = max(matching, key=lambda r: (r.priority, r.every, r.rule_id))
    return SlotDecision(kind=SlotKind.POOL, pool_id=best.pool_id, rule_id=best.rule_id)


def passes_filters(candidate: CandidateTrack, filters: Iterable[FilterRule]) -> bool:
    """True when the candidate is not excluded by any active filter rule."""
    for f in filters:
        if f.exclude_tempo_class and candidate.tempo_class == f.exclude_tempo_class:
            return False
        if f.exclude_mood_tags and (candidate.mood_tags & f.exclude_mood_tags):
            return False
    return True


def pick_pool_track(
    candidates: Sequence[CandidateTrack],
    excluded: set[str],
    filters: Iterable[FilterRule],
) -> str | None:
    """Draw the top pre-ranked candidate, skipping recently played and filtered.

    Candidates arrive ranked (affinity desc, then global rank). If every eligible
    track is excluded by the recency window, we relax the window rather than leave
    the slot empty — but still respect filters. Returns ``None`` only when no
    candidate satisfies the filters at all.
    """
    filters = list(filters)
    eligible = [c for c in candidates if passes_filters(c, filters)]
    for c in eligible:
        if c.catalog_id not in excluded:
            return c.catalog_id
    # Recency window exhausted the pool; relax it to keep the queue moving.
    return eligible[0].catalog_id if eligible else None


def _boost_matches(boost: BoostRule, candidate: CandidateTrack) -> bool:
    return (
        (not boost.match_era or candidate.era == boost.match_era)
        and (not boost.match_tempo_class or candidate.tempo_class == boost.match_tempo_class)
        and (not boost.match_mood_tags or bool(boost.match_mood_tags & candidate.mood_tags))
    )


def score_free_candidates(
    candidates: Sequence[CandidateTrack],
    boosts: Sequence[BoostRule],
    filters: Iterable[FilterRule],
    recent: set[str],
) -> list[str]:
    """Rank free-slot candidates by affinity, boost multipliers, recency penalty.

    Returns catalog ids best-first. Recently played tracks are penalized (not
    excluded) so they can still appear when nothing fresher scores higher.
    """
    filters = list(filters)
    scored: list[tuple[float, str]] = []
    for c in candidates:
        if not passes_filters(c, filters):
            continue
        score = c.affinity if c.affinity is not None else 0.0
        for b in boosts:
            if _boost_matches(b, c):
                score *= b.weight
        if c.catalog_id in recent:
            score *= 0.5
        scored.append((score, c.catalog_id))
    # Highest score first; catalog_id as a stable deterministic tie-break.
    scored.sort(key=lambda t: (-t[0], t[1]))
    return [cid for _, cid in scored]
