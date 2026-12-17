"""Rule visibility and deactivation for the UI.

Rule *creation* is an agent concern (rules-mcp, Phase 2); Phase 1 only reads and
deactivates. Rules are never deleted (spec §12) — deactivation sets a timestamp.
"""

from __future__ import annotations

import datetime as dt
import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from music_agent_api.deps import CurrentUser, DbSession
from music_agent_api.schemas import RulesResponse, RuleView
from music_agent_common.db.models import Rule

router = APIRouter(prefix="/rules", tags=["rules"])


def _view(rule: Rule) -> RuleView:
    return RuleView(
        rule_id=rule.id,
        type=rule.type,
        spec=rule.spec,
        priority=rule.priority,
        scope=rule.scope,
        created_by=rule.created_by,
        source_utterance=rule.source_utterance,
        ttl_expires_at=rule.ttl_expires_at,
        deactivated_at=rule.deactivated_at,
    )


@router.get("", response_model=RulesResponse)
async def list_rules(
    user_id: CurrentUser, db: DbSession, include_expired: bool = False
) -> RulesResponse:
    now = dt.datetime.now(dt.UTC)
    conditions = [Rule.user_id == user_id, Rule.deactivated_at.is_(None)]
    if not include_expired:
        conditions.append((Rule.ttl_expires_at.is_(None)) | (Rule.ttl_expires_at > now))
    rows = (await db.scalars(select(Rule).where(*conditions))).all()
    return RulesResponse(rules=[_view(r) for r in rows])


@router.post("/{rule_id}/deactivate", response_model=RuleView)
async def deactivate_rule(rule_id: uuid.UUID, user_id: CurrentUser, db: DbSession) -> RuleView:
    rule = await db.get(Rule, rule_id)
    if rule is None or rule.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown rule.")
    if rule.deactivated_at is None:
        rule.deactivated_at = dt.datetime.now(dt.UTC)
    return _view(rule)
