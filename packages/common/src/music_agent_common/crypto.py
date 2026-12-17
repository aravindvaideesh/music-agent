"""Encryption for Apple Music user tokens at rest (``music_tokens``).

Uses Fernet (AES-128-CBC + HMAC) with a key from settings. The key is required:
the ``PUT /me/music-token`` path cannot function without it, and we fail loudly
rather than storing plaintext.
"""

from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet

from music_agent_common.config import get_settings


class EncryptionNotConfiguredError(RuntimeError):
    """Raised when music-token encryption is used without a configured key."""


@lru_cache
def _fernet() -> Fernet:
    key = get_settings().music_token_fernet_key
    if not key:
        raise EncryptionNotConfiguredError(
            "music_token_fernet_key is not set. Generate one with "
            "`Fernet.generate_key()` and set MUSIC_TOKEN_FERNET_KEY."
        )
    return Fernet(key.encode("utf-8"))


def encrypt(plaintext: bytes) -> bytes:
    """Encrypt bytes for storage in ``music_tokens.encrypted_token``."""
    return _fernet().encrypt(plaintext)


def decrypt(ciphertext: bytes) -> bytes:
    """Decrypt bytes previously produced by :func:`encrypt`."""
    return _fernet().decrypt(ciphertext)
