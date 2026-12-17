"""Background jobs service.

Pool builder (Phase 1) plus the mood tagger and nightly curation entrypoints
(later phases). Only the pool builder is implemented so far.
"""

from music_agent_jobs.pool_builder import build_all, build_pool, load_pool_configs

__all__ = ["build_all", "build_pool", "load_pool_configs"]
