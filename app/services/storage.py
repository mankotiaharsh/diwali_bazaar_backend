"""Supabase Storage over its REST API, using the service_role key (server side only)."""

import logging
from urllib.parse import quote

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class StorageError(Exception):
    pass


class SupabaseStorage:
    def __init__(self, settings: Settings):
        self.enabled = settings.photos_enabled
        self.bucket = settings.supabase_bucket
        self._base = f"{settings.supabase_url}/storage/v1"
        key = settings.supabase_service_key.get_secret_value()
        self._client = httpx.AsyncClient(
            base_url=self._base,
            headers={"Authorization": f"Bearer {key}", "apikey": key},
            timeout=httpx.Timeout(20.0, connect=5.0),
        )

    def _check(self, response: httpx.Response, action: str) -> None:
        if response.status_code >= 400:
            raise StorageError(f"Supabase Storage {action} failed: {response.status_code} {response.text[:200]}")

    async def upload(self, path: str, data: bytes, content_type: str) -> None:
        if not self.enabled:
            raise StorageError("Supabase Storage is not configured")
        try:
            r = await self._client.post(
                f"/object/{self.bucket}/{quote(path)}",
                content=data,
                headers={"Content-Type": content_type, "x-upsert": "false", "cache-control": "max-age=31536000"},
            )
        except httpx.HTTPError as exc:
            raise StorageError(f"Could not reach Supabase Storage: {exc.__class__.__name__}") from exc
        self._check(r, "upload")

    async def signed_urls(self, paths: list[str], expires_in: int = 6 * 3600) -> dict[str, str]:
        """Temporary links to private files. Missing files are left out."""
        if not paths or not self.enabled:
            return {}
        try:
            r = await self._client.post(f"/object/sign/{self.bucket}", json={"expiresIn": expires_in, "paths": paths})
        except httpx.HTTPError as exc:
            raise StorageError(f"Could not reach Supabase Storage: {exc.__class__.__name__}") from exc
        self._check(r, "sign")
        out = {}
        for item in r.json():
            signed = item.get("signedURL") or item.get("signedUrl")
            if signed and not item.get("error"):
                out[item["path"]] = signed if signed.startswith("http") else f"{self._base}{signed}"
        return out

    async def remove(self, paths: list[str]) -> None:
        if not paths or not self.enabled:
            return
        try:
            r = await self._client.request("DELETE", f"/object/{self.bucket}", json={"prefixes": paths})
        except httpx.HTTPError as exc:
            raise StorageError(f"Could not reach Supabase Storage: {exc.__class__.__name__}") from exc
        self._check(r, "delete")

    async def aclose(self) -> None:
        await self._client.aclose()
