"""Value types the deterministic scheduler operates on, plus ORM-rule parsing.

The scheduler core (``services/scheduler``) is pure: it consumes these immutable
dataclasses and returns :class:`PlannedSlot` decisions. Keeping the vocabulary in
``common`` lets both the scheduler and the data-access layer speak it without a
service importing another service.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from music_agent_common.models.rules import (
    BoostSpec,
    FilterSpec,
    RuleType,
    SlotSpec,
)


class SlotKind(StrEnum):
    POOL = "pool"
    FREE = "free"


@dataclass(frozen=True)
class SlotRule:
    rule_id: str
    every: int
    pool_id: str
    priority: int


@dataclass(frozen=True)
class FilterRule:
    rule_id: str
    exclude_mood_tags: frozenset[str] = frozenset()
    exclude_tempo_class: str | None = None


@dataclass(frozen=True)
class BoostRule:
    rule_id: str
    weight: float
    match_era: str | None = None
    match_tempo_class: str | None = None
    match_mood_tags: frozenset[str] = frozenset()


@dataclass(frozen=True)
class CandidateTrack:
    """A track the scheduler may draw, with the attributes rules match against."""

    catalog_id: str
    affinity: float | None = None
    global_rank: int | None = None
    tempo_class: str | None = None
    mood_tags: frozenset[str] = frozenset()
    era: str | None = None
    language: str | None = None


@dataclass(frozen=True)
class SlotDecision:
    kind: SlotKind
    pool_id: str | None = None
    rule_id: str | None = None


@dataclass(frozen=True)
class PlannedSlot:
    position: int
    catalog_id: str
    selected_by: str
    kind: SlotKind
    pool_id: str | None = None


@dataclass
class ParsedRules:
    slots: list[SlotRule] = field(default_factory=list)
    filters: list[FilterRule] = field(default_factory=list)
    boosts: list[BoostRule] = field(default_factory=list)


class RuleRow(Protocol):
    """Structural type satisfied by the ``rules`` ORM row (and test doubles)."""

    id: Any
    type: str
    spec: dict[str, Any]
    priority: int


def parse_rules(rows: Iterable[RuleRow]) -> ParsedRules:
    """Turn active ``rules`` rows into the typed rule sets the scheduler uses.

    Specs are validated through the Pydantic models, so a malformed spec raises
    rather than silently mis-scheduling.
    """
    parsed = ParsedRules()
    for row in rows:
        rule_id = str(row.id)
        if row.type == RuleType.SLOT:
            slot_spec = SlotSpec.model_validate(row.spec)
            parsed.slots.append(
                SlotRule(
                    rule_id=rule_id,
                    every=slot_spec.every,
                    pool_id=slot_spec.pool_id,
                    priority=row.priority,
                )
            )
        elif row.type == RuleType.FILTER:
            excl = FilterSpec.model_validate(row.spec).exclude
            parsed.filters.append(
                FilterRule(
                    rule_id=rule_id,
                    exclude_mood_tags=frozenset(m.value for m in (excl.mood_tags or [])),
                    exclude_tempo_class=excl.tempo_class.value if excl.tempo_class else None,
                )
            )
        elif row.type == RuleType.BOOST:
            boost_spec = BoostSpec.model_validate(row.spec)
            match = boost_spec.match
            parsed.boosts.append(
                BoostRule(
                    rule_id=rule_id,
                    weight=boost_spec.weight,
                    match_era=match.era.value if match.era else None,
                    match_tempo_class=match.tempo_class.value if match.tempo_class else None,
                    match_mood_tags=frozenset(t.value for t in (match.mood_tags or [])),
                )
            )
    return parsed
