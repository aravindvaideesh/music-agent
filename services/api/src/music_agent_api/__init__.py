"""FastAPI backend service.

Hosts auth/session endpoints, event ingest, the queue snapshot + SSE stream, and
rule visibility. The natural-language ``POST /commands`` endpoint arrives in
Phase 2 with the orchestrator.
"""

from music_agent_api.app import app, create_app

__all__ = ["app", "create_app"]
