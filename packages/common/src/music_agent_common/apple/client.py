"""Thin async client over the Apple Music Catalog API.

Only the read endpoints the pool builder needs are implemented. Responses are
returned as the raw Apple resource dicts (``{"id", "type", "attributes", ...}``);
normalization into ``TrackSummary`` happens in the caller so this stays a faithful
transport layer.
"""

from __future__ import annotations

from types import TracebackType
from typing import Any, Self

import httpx

from music_agent_common.apple.token import developer_token
from music_agent_common.config import get_settings

_BASE_URL = "https://api.music.apple.com/v1"


class AppleMusicError(RuntimeError):
    """Non-2xx response from the Apple Music API."""

    def __init__(self, status_code: int, body: str) -> None:
        super().__init__(f"Apple Music API returned {status_code}: {body[:500]}")
        self.status_code = status_code


class AppleMusicClient:
    def __init__(
        self,
        *,
        storefront: str | None = None,
        token: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._storefront = storefront or get_settings().apple_default_storefront
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=_BASE_URL,
            headers={"Authorization": f"Bearer {token or developer_token()}"},
            timeout=30.0,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        response = await self._client.get(path, params=params)
        if response.status_code >= 400:
            raise AppleMusicError(response.status_code, response.text)
        data: dict[str, Any] = response.json()
        return data

    async def _paginate(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        """Follow ``next`` links, accumulating ``data`` items."""
        items: list[dict[str, Any]] = []
        next_path: str | None = path
        next_params: dict[str, Any] | None = params
        while next_path:
            payload = await self._get(next_path, next_params)
            items.extend(payload.get("data", []))
            # Apple's `next` is a full path with the query already embedded.
            next_path = payload.get("next")
            next_params = None
        return items

    async def search_songs(self, term: str, limit: int = 25) -> list[dict[str, Any]]:
        payload = await self._get(
            f"/catalog/{self._storefront}/search",
            {"term": term, "types": "songs", "limit": min(limit, 25)},
        )
        songs: list[dict[str, Any]] = payload.get("results", {}).get("songs", {}).get("data", [])
        return songs

    async def search_artists(self, term: str, limit: int = 5) -> list[dict[str, Any]]:
        payload = await self._get(
            f"/catalog/{self._storefront}/search",
            {"term": term, "types": "artists", "limit": min(limit, 25)},
        )
        artists: list[dict[str, Any]] = (
            payload.get("results", {}).get("artists", {}).get("data", [])
        )
        return artists

    async def get_artist_albums(self, artist_id: str, limit: int = 100) -> list[dict[str, Any]]:
        return await self._paginate(
            f"/catalog/{self._storefront}/artists/{artist_id}/albums",
            {"limit": min(limit, 100)},
        )

    async def get_album_tracks(self, album_id: str) -> list[dict[str, Any]]:
        return await self._paginate(
            f"/catalog/{self._storefront}/albums/{album_id}/tracks", {"limit": 100}
        )
