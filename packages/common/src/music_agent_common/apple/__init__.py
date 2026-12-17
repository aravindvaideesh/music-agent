"""Apple Music Catalog API client + MusicKit developer-token minting.

Shared by the pool-builder job now and by catalog-mcp in Phase 2.
"""

from music_agent_common.apple.client import AppleMusicClient, AppleMusicError
from music_agent_common.apple.token import AppleAuthNotConfiguredError, developer_token

__all__ = [
    "AppleAuthNotConfiguredError",
    "AppleMusicClient",
    "AppleMusicError",
    "developer_token",
]
