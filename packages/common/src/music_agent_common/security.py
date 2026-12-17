"""Opaque session tokens.

A session token is a high-entropy random string handed to the client. Only its
SHA-256 hash is ever stored (``sessions.token_hash``), so a database leak does
not expose usable tokens. The same token is what the orchestrator later forwards
to MCP servers as a bearer credential.
"""

from __future__ import annotations

import hashlib
import secrets

# 32 bytes -> ~43 char urlsafe string. Plenty of entropy for a bearer token.
_TOKEN_NBYTES = 32


def generate_token() -> str:
    """Return a new random opaque session token (the plaintext given to clients)."""
    return secrets.token_urlsafe(_TOKEN_NBYTES)


def hash_token(token: str) -> str:
    """Return the SHA-256 hex digest stored in ``sessions.token_hash``."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
